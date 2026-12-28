/** The rating examples page's spots as its HTML holds them (docs/generator/rating_examples.py), and which are drawn. */
type Position = [number, number];
export type Spot = { lines: Position[][] } | { point: Position };

const isPosition = (at: unknown): at is Position => Array.isArray(at) && at.length === 2 && at.every(Number.isFinite);

export function readSpot(host: HTMLElement): Spot | null {
  try {
    const spot = JSON.parse(host.dataset.spot ?? "") as { lines?: unknown; point?: unknown };
    if (isPosition(spot.point)) return { point: spot.point };
    const lines = spot.lines;
    if (Array.isArray(lines) && lines.length && lines.every((l) => Array.isArray(l) && l.length > 1 && l.every(isPosition))) return { lines: lines as Position[][] };
  } catch {
    // Not a spot: no map.
  }
  return null;
}

const positions = (spot: Spot): Position[] => ("point" in spot ? [spot.point] : spot.lines.flat());

export function extentOf(spot: Spot): [Position, Position] {
  const lons = positions(spot).map((p) => p[0]);
  const lats = positions(spot).map((p) => p[1]);
  return [
    [Math.min(...lons), Math.min(...lats)],
    [Math.max(...lons), Math.max(...lats)],
  ];
}

export function spotFeatures(spot: Spot) {
  const geometries = "point" in spot ? [{ type: "Point", coordinates: spot.point }] : spot.lines.map((coordinates) => ({ type: "LineString", coordinates }));
  return { type: "FeatureCollection", features: geometries.map((geometry) => ({ type: "Feature", properties: {}, geometry })) };
}

/** Draws each spot's map while it is on or near the screen; one that can't be drawn (no WebGL) is hidden for good. */
export function watchSpots(doc: Document, draw: (host: HTMLElement, spot: Spot) => () => void): void {
  const drawn = new Map<Element, () => void>();
  const seen = new IntersectionObserver(
    (entries) => {
      for (const { target, isIntersecting } of entries) {
        const host = target as HTMLElement;
        const remove = drawn.get(host);
        if (!isIntersecting) {
          remove?.();
          drawn.delete(host);
        } else if (!remove) {
          try {
            drawn.set(host, draw(host, readSpot(host)!));
          } catch {
            seen.unobserve(host);
            host.hidden = true;
          }
        }
      }
    },
    { rootMargin: "400px 0px" },
  );
  for (const host of doc.querySelectorAll<HTMLElement>(".spot-map[data-spot]")) {
    if (!readSpot(host)) continue;
    host.hidden = false;
    host.setAttribute("aria-hidden", "true");
    seen.observe(host);
  }
}
