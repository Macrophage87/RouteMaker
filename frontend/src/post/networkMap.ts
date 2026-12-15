/**
 * What a Network and advocacy post's headline map draws (networkPage.ts), read from the page's data
 * (core/network_posts.py map_data). Kept apart from the map code so it can be tested without a browser.
 */

export type Position = [number, number];

/** A section the map draws (network_posts.map_data). */
export interface NetworkSection {
  id: string;
  heading: string;
  marker: string;
  at: Position;
  shape: { type: "Point"; coordinates: Position } | { type: "LineString"; coordinates: Position[] } | { type: "MultiLineString"; coordinates: Position[][] };
}

export function readNetworkData(doc: Pick<Document, "getElementById"> = document): NetworkSection[] {
  const text = doc.getElementById("network-data")?.textContent;
  if (!text) return [];
  try {
    const sections = (JSON.parse(text) as { sections?: NetworkSection[] }).sections;
    return Array.isArray(sections) ? sections.filter((s) => typeof s.id === "string" && s.shape) : [];
  } catch {
    return [];
  }
}

function positions(shape: NetworkSection["shape"]): Position[] {
  if (shape.type === "Point") return [shape.coordinates];
  if (shape.type === "LineString") return shape.coordinates;
  return shape.coordinates.flat();
}

/** Every shape's extent as [[west, south], [east, north]]. */
export function extentOf(sections: readonly NetworkSection[]): [Position, Position] {
  let [west, south, east, north] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const [lon, lat] of sections.flatMap((s) => positions(s.shape))) {
    west = Math.min(west, lon);
    east = Math.max(east, lon);
    south = Math.min(south, lat);
    north = Math.max(north, lat);
  }
  return [
    [west, south],
    [east, north],
  ];
}

/** The shapes as one collection, each feature naming its section's anchor. */
export function shapeFeatures(sections: readonly NetworkSection[]) {
  return {
    type: "FeatureCollection" as const,
    features: sections.map((s) => ({ type: "Feature" as const, properties: { id: s.id }, geometry: s.shape })),
  };
}

/** A marker: its label on the map, for a pointer only (the map is hidden from screen readers; the page's list of
 * places is the keyboard's and the screen reader's way to each place). */
export function markerOf(doc: Document, section: NetworkSection): HTMLElement {
  const marker = doc.createElement("div");
  marker.className = section.shape.type === "Point" ? "mark network-mark point" : "mark network-mark";
  marker.textContent = section.marker || "•";
  marker.title = section.heading;
  marker.dataset.id = section.id;
  return marker;
}
