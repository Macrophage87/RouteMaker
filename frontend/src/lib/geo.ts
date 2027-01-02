/** Plain geometry the planner needs: distances, the point list, the coverage box. */

export type LonLat = [number, number];

/**
 * settings.COVERAGE_BBOX, (west, south, east, north). tests/test_frontend.py
 * holds the two equal, so a change to the region is a change here too.
 */
export const COVERAGE_BBOX: readonly [number, number, number, number] = [-78.05, 38.2, -76.02, 39.72];

/**
 * The API's ceiling on points per request (core/api.py MAX_POINTS): 2 to 200. Stephen, 2026-11-18, of the old 25:
 * "remove this limit"; 200 is only the abuse guard, a point about every 0.6 mi on the longest ride allowed.
 */
export const MAX_POINTS = 200;

const EARTH_RADIUS_M = 6_371_008.8;

function toRadians(degrees: number): number {
  return (degrees * Math.PI) / 180;
}

export function haversineM(a: LonLat, b: LonLat): number {
  const dLat = toRadians(b[1] - a[1]);
  const dLon = toRadians(b[0] - a[0]);
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRadians(a[1])) * Math.cos(toRadians(b[1])) * Math.sin(dLon / 2) ** 2;
  return 2 * EARTH_RADIUS_M * Math.asin(Math.min(1, Math.sqrt(h)));
}

export function pathLengthM(points: readonly LonLat[]): number {
  let total = 0;
  for (let i = 1; i < points.length; i += 1) total += haversineM(points[i - 1], points[i]);
  return total;
}

/** One area's box, (west, south, east, north). */
export type Box = readonly [number, number, number, number];

/** Southwest Florida's box (settings.SOUTHWEST_FLORIDA_BBOX; the owner, 2026-11-23). */
export const SOUTHWEST_FLORIDA_BBOX: Box = [-82.75, 25.65, -80.7, 27.45];

/**
 * The map's areas (core.api.coverage_geometry, routemaker.coverage): the home box and every separate area the
 * site may serve (settings.KNOWN_COVERAGE_AREAS) until GET /api/coverage answers, then one ring per area it
 * serves (with last visit's rings before them meanwhile, lib/openingView.ts). They are only a start: nothing a link
 * names is dropped for being outside them (lib/planHash.ts); the site refuses a point it does not serve itself.
 * A later area (Southwest Florida, the owner, 2026-11-23) is its own island of roads, so a point is covered in any of
 * them and the land between them is not. An area with others joined to it (Virginia, the owner, 2026-12-08)
 * is drawn to their outlines, with a ring of its own for each piece across the water.
 */
let areas: readonly (readonly LonLat[])[] = [COVERAGE_BBOX, SOUTHWEST_FLORIDA_BBOX].map(boxRing);
/** Whether GET /api/coverage has said which areas the site serves. */
let served = false;
/** The opened link's points: the map pans to them until the areas are known. */
let linked: readonly LonLat[] = [];

function boxRing([west, south, east, north]: Box): LonLat[] {
  return [[west, south], [east, south], [east, north], [west, north], [west, south]];
}

function ringBox(ring: readonly LonLat[]): Box {
  const lons = ring.map((p) => p[0]);
  const lats = ring.map((p) => p[1]);
  return [Math.min(...lons), Math.min(...lats), Math.max(...lons), Math.max(...lats)];
}

/** Each area's box: the rectangle around its ring. */
export function coverageAreas(): readonly Box[] {
  return areas.map(ringBox);
}

/** Each area's ring. */
export const coverageOutlines = (): readonly (readonly LonLat[])[] => areas;

/** Take the areas as boxes; an empty list keeps the ones held. */
export function setCoverageAreas(next: readonly Box[]): void {
  setCoverageRings(next.map(boxRing));
}

/**
 * Last visit's rings (lib/openingView.ts restoreAreas), held before the built-in ones until GET /api/coverage
 * answers, so a far-away spot is on the map at once.
 */
export function addKeptRings(kept: readonly (readonly number[])[][]): void {
  if (kept.length > 0) areas = [...kept.map((ring) => ring.map((p) => [p[0], p[1]] as LonLat)), ...[COVERAGE_BBOX, SOUTHWEST_FLORIDA_BBOX].map(boxRing)];
}

/** Take the areas' rings GET /api/coverage served; an empty list keeps the ones held. */
export function setCoverageRings(next: readonly (readonly (readonly number[])[])[]): void {
  if (next.length === 0) return;
  areas = next.map((ring) => ring.map((p) => [p[0], p[1]] as LonLat));
  served = true;
}

/** The areas GET /api/coverage served; null until it has answered. */
export function servedRings(): readonly (readonly LonLat[])[] | null {
  return served ? areas : null;
}

export function holdLinked(points: readonly LonLat[]): void {
  linked = points;
}

/** Whether the point is inside the ring or on its edge (the API's boxes take their edges too). */
function inRing(ring: readonly LonLat[], [lon, lat]: LonLat): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i, i += 1) {
    const [xi, yi] = ring[i];
    const [xj, yj] = ring[j];
    const onEdge =
      (xi - lon) * (yj - lat) === (xj - lon) * (yi - lat) &&
      lon >= Math.min(xi, xj) && lon <= Math.max(xi, xj) && lat >= Math.min(yi, yj) && lat <= Math.max(yi, yj);
    if (onEdge) return true;
    if (yi > lat !== yj > lat && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

/** The box of the area a point is in (the rectangle around it), or null outside them all. */
export function areaOf(point: LonLat): Box | null {
  const ring = areas.find((r) => inRing(r, point));
  return ring ? ringBox(ring) : null;
}

/** How far past the areas' rectangle the map may be panned, degrees. */
export const MAX_BOUNDS_PAD = 0.4;

/** The one rectangle around every area (and an opened link's points, until the areas are known): how far the map may be panned. */
export function coverageEnvelope(): Box {
  const all = areas.flat();
  return ringBox(served ? all : [...all, ...linked]);
}

/** A place on the earth the map can show. */
export function isPlace([lon, lat]: LonLat): boolean {
  return Math.abs(lon) <= 180 && Math.abs(lat) <= 85;
}

/** Outside every area the site says it serves; false until it has said. */
export function knownOutside(point: LonLat): boolean {
  return served && !insideCoverage(point);
}

export function insideCoverage(point: LonLat): boolean {
  return areas.some((ring) => inRing(ring, point));
}

/** How long a location outside the areas held so far waits for GET /api/coverage (our default). */
const AREAS_WAIT_MS = 6_000;
let coverageSettled: () => void = () => {};
const coverageAsked = new Promise<void>((resolve) => (coverageSettled = resolve));

/** GET /api/coverage has answered, or failed: nothing waits for it any more. */
export function settleCoverage(): void {
  coverageSettled();
}

/** Until `point` can be judged: at once inside the areas held, else once the site has said its own, or AREAS_WAIT_MS. */
export async function untilJudged(point: LonLat): Promise<void> {
  if (!insideCoverage(point)) await untilAreasKnown();
}

/** Until the site has said its areas, or AREAS_WAIT_MS. */
export async function untilAreasKnown(): Promise<void> {
  if (served) return;
  let timer: ReturnType<typeof setTimeout> | undefined;
  await Promise.race([coverageAsked, new Promise<void>((resolve) => (timer = setTimeout(resolve, AREAS_WAIT_MS)))]);
  clearTimeout(timer);
}

/**
 * The point list after one more click. The first click is the start and the
 * second the end; after that a click is a via, inserted on the leg it lengthens
 * least, so the start and end stay where the rider put them. Past the API's
 * ceiling the list is returned unchanged.
 *
 * With `loop` on (OWNER-DECISIONS 374) the ride is a cycle that starts and
 * finishes at the first point, so every click after the start is a via: even
 * the second click (no end to place), and the closing leg, last point back to
 * the start, is a slot too. Choosing it appends the click as the new last
 * point, and a tie with another leg goes to the closing one. The tie decides
 * the second stop (the third point): with a start and one stop the closing
 * leg costs exactly what the way out does, so the stop is appended and the
 * stops are visited in the order they were clicked.
 */
export function addPoint(points: readonly LonLat[], point: LonLat, loop = false): LonLat[] {
  if (points.length >= MAX_POINTS) return [...points];
  if (points.length < 2) return [...points, point];
  let bestIndex = 1;
  let bestCost = Number.POSITIVE_INFINITY;
  for (let i = 1; i < points.length; i += 1) {
    const cost =
      haversineM(points[i - 1], point) + haversineM(point, points[i]) - haversineM(points[i - 1], points[i]);
    if (cost < bestCost) {
      bestCost = cost;
      bestIndex = i;
    }
  }
  if (loop) {
    const last = points[points.length - 1];
    const closing = haversineM(last, point) + haversineM(point, points[0]) - haversineM(last, points[0]);
    if (closing <= bestCost) return [...points, point];
  }
  return [...points.slice(0, bestIndex), point, ...points.slice(bestIndex)];
}

/**
 * How much longer the route is than the straight lines between its points.
 * Flagged when it is at least twice as long and at least 3 km more, which is
 * where a rider would want to know why (a Mass Ride with no roadway crossing
 * nearby, today, can run to many times the straight line).
 */
export function detour(points: readonly LonLat[], routeM: number): { ratio: number; flagged: boolean } {
  const straight = pathLengthM(points);
  if (!(straight > 0) || !(routeM > 0)) return { ratio: 1, flagged: false };
  const ratio = routeM / straight;
  return { ratio, flagged: ratio >= 2 && routeM - straight >= 3000 };
}

/** The slippy-map tile holding a point at zoom z. */
export function lonLatToTile([lon, lat]: LonLat, z: number): { x: number; y: number; z: number } {
  const n = 2 ** z;
  const x = Math.floor(((lon + 180) / 360) * n);
  const latRad = toRadians(lat);
  const y = Math.floor(((1 - Math.log(Math.tan(latRad) + 1 / Math.cos(latRad)) / Math.PI) / 2) * n);
  return { x: Math.min(n - 1, Math.max(0, x)), y: Math.min(n - 1, Math.max(0, y)), z };
}
