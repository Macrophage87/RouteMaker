/**
 * Place search with no signal (Go with no signal; Stephen, 2026-12-03, "Both: saved places + offline search"): when
 * the place search cannot reach the server, the search box asks this phone instead. It finds, by name:
 * - Home and the saved places kept on this device (lib/myGo.ts, lib/favoritePlaces.ts favoritesCopy) and the recent
 *   places (lib/recentPlaces.ts);
 * - in the kept fallback maps round the search's spot (lib/openPacks.ts groundsForSearch), their named places (towns, parks,
 *   trailheads, stations, food, shops; pipeline/offline_places.py) and its streets and trails, each street at its
 *   stretch nearest the spot;
 * - the bikeshare docks and transit stops kept with those maps (lib/offlinePlaces.ts), and Metro's and the Penn Line's
 *   stations (lib/railData.ts), each once: not one the maps' places name already. Bus stops come last.
 * Each word typed must begin a word of the name ("rock cr" finds Rock Creek Trail). Saved places first, then recent
 * ones, then the name typed (geocode.ts nameFit), then names that begin with it, each nearest first. Not Photon: no house numbers and no spelling
 * mistakes forgiven. Nothing is sent or kept.
 */
import { nameFit, type Place } from "./geocode.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { favoritesCopy } from "./favoritePlaces.ts";
import { readStartMyGo } from "./myGo.ts";
import { EDGE_FIELDS, GRAPH_DEG, type CorridorGraph } from "./offlineRouter.ts";
import { openForPlan } from "./offlinePlan.ts";
import { placesNear } from "./offlinePlaces.ts";
import { groundsForSearch } from "./openPacks.ts";
import { RAIL_STATIONS } from "./railData.ts";
import { readRecentPlaces } from "./recentPlaces.ts";
import type { PackStore } from "./regionPack.ts";
import { t } from "./i18n.ts";

/** At most this many places found (Photon's list is about as long). Our default. */
export const OFFLINE_RESULTS = 8;

/** A name as words: lower case, accents and punctuation dropped. */
export function words(text: string): string[] {
  return text
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .split(/[^\p{L}\p{N}]+/u)
    .filter(Boolean);
}

/** Whether every word of the query begins a word of the name; 2 when the name itself begins with the query, 1 otherwise, 0 not a match. */
export function matchScore(query: readonly string[], name: string): number {
  if (!query.length) return 0;
  const named = words(name);
  if (!query.every((q) => named.some((w) => w.startsWith(q)))) return 0;
  return query.every((q, i) => named[i]?.startsWith(q) && (i === query.length - 1 || named[i] === q)) ? 2 : 1;
}

/** The pack's places, as the pipeline writes them: [name, kind index, lon, lat in whole GRAPH_DEG]. */
interface PackPlaces {
  places?: unknown;
  place_kinds?: unknown;
}

const streetsByName = new WeakMap<CorridorGraph, Map<number, number[]>>();

function streetEdges(g: CorridorGraph): Map<number, number[]> {
  const known = streetsByName.get(g);
  if (known) return known;
  const by = new Map<number, number[]>();
  for (let e = 0; e < g.edges.length / EDGE_FIELDS; e++) {
    const name = g.edges[e * EDGE_FIELDS + 5];
    if (name < 0) continue;
    const list = by.get(name);
    if (list) list.push(e);
    else by.set(name, [e]);
  }
  streetsByName.set(g, by);
  return by;
}

function nodePoint(g: CorridorGraph, n: number): LonLat {
  return [g.nodes[n * 2] * GRAPH_DEG, g.nodes[n * 2 + 1] * GRAPH_DEG];
}

// The map's kinds (pipeline/offline_places.py KINDS) as the OSM tag the search shows a type by (geocode.ts placeType).
const KIND_TAG: Record<string, [string, string]> = {
  town: ["place", "town"],
  park: ["leisure", "park"],
  station: ["public_transport", "station"],
  food: ["amenity", "restaurant"],
  shop: ["shop", "yes"],
  bike: ["shop", "bicycle"],
  fuel: ["amenity", "fuel"],
};

interface Found {
  place: Place;
  rank: number;
  distM: number;
}

/**
 * A map place's rank after the saved (0) and recent (1) ones: 2 for the place or street typed by its whole name, so
 * Union Station comes before a nearer Union Station Drive; then by matchScore, a business among them: its
 * nearest branch is wanted, however each one's name is written.
 */
function packRank(place: Place, query: readonly string[], score: number): number {
  const fit = nameFit(place, query.join(" "));
  return fit === "asked" || (fit === "equal" && !/^(street|food|shop|bike|fuel)$/.test(place.kind)) ? 2 : 5 - score;
}

/** A shop this far from a place whose name it begins with is not that place's own. Our default, unmeasured. */
const OWN_SHOP_M = 8_000;

/**
 * For a map built before gas stations had a kind of their own ("fuel", 0.55), whose "place" may be a school or a gas
 * station: one farther off than a shop of its name, or of a longer one far from it ("Giant", "Giant Food"), is taken as a
 * branch, for the order here and the search box's own (geocode.ts nearestFirst). A college's own bookstore is near it.
 */
function asBranches(found: readonly Found[]): void {
  const shops = found.filter(({ place }) => place.kind === "shop" || place.kind === "food").map((f) => ({ ...f, name: `${words(f.place.name).join(" ")} ` }));
  for (const { place, distM } of found) {
    if (place.kind !== "place") continue;
    const name = `${words(place.name).join(" ")} `;
    const branch = shops.some((s) => s.distM < distM && (s.name === name || (s.name.startsWith(name) && haversineM([s.place.lon, s.place.lat], [place.lon, place.lat]) > OWN_SHOP_M)));
    if (branch) Object.assign(place, { kind: "shop", osm_key: "shop", osm_value: "yes" });
  }
}

/** The places in an opened pack named by `query`: its named places, and its streets at the stretch nearest `near`. */
export function packMatches(graph: CorridorGraph & PackPlaces, query: readonly string[], near: LonLat | null): Found[] {
  const found: Found[] = [];
  const dist = (p: LonLat) => (near ? haversineM(near, p) : 0);
  const kinds = Array.isArray(graph.place_kinds) ? (graph.place_kinds as unknown[]) : [];
  if (Array.isArray(graph.places)) {
    for (const row of graph.places as unknown[]) {
      if (!Array.isArray(row) || typeof row[0] !== "string" || typeof row[2] !== "number" || typeof row[3] !== "number") continue;
      const score = matchScore(query, row[0]);
      if (!score) continue;
      const point: LonLat = [row[2] * GRAPH_DEG, row[3] * GRAPH_DEG];
      const kind = typeof kinds[row[1] as number] === "string" ? (kinds[row[1] as number] as string) : "other";
      const tag = KIND_TAG[kind];
      const osm = tag ? { osm_key: tag[0], osm_value: tag[1] } : {};
      const place: Place = { name: row[0], label: row[0], lon: point[0], lat: point[1], kind, ...osm };
      found.push({ place, rank: score, distM: dist(point) });
    }
  }
  if (!kinds.includes("fuel")) asBranches(found);
  for (const f of found) f.rank = packRank(f.place, query, f.rank);
  const streets = streetEdges(graph);
  graph.names.forEach((name, index) => {
    const score = matchScore(query, name);
    if (!score) return;
    // The street's stretch nearest the spot: the middle of its edge whose first node is nearest.
    let best: { p: LonLat; d: number } | null = null;
    for (const e of streets.get(index) ?? []) {
      const a = nodePoint(graph, graph.edges[e * EDGE_FIELDS]);
      const b = nodePoint(graph, graph.edges[e * EDGE_FIELDS + 1]);
      const mid: LonLat = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      const d = dist(mid);
      if (!best || d < best.d) best = { p: mid, d };
      if (!near) break;
    }
    if (!best) return;
    const place: Place = { name, label: name, lon: best.p[0], lat: best.p[1], kind: "street" };
    found.push({ place, rank: packRank(place, query, score), distM: best.d });
  });
  return found;
}

/** Docks and stops are looked for this far round the spot, as the squares are (squares.ts OPEN_MILES). */
const STOP_MILES = 10;
/** A station of one name this near another found is the same one. Our default. */
const SAME_STATION_M = 400;

/** The kept docks and stops, and the app's own stations, named by `query`. */
async function stopMatches(query: readonly string[], near: LonLat | null): Promise<Found[]> {
  const { docks, stops } = await placesNear(near ? [near] : [], STOP_MILES);
  const found: Found[] = [];
  const add = (name: string, at: LonLat, kind: string, osm_key: string, osm_value: string, later = 0) => {
    const score = matchScore(query, name);
    if (!score) return;
    const place: Place = { name, label: name, lon: at[0], lat: at[1], kind, osm_key, osm_value };
    found.push({ place, rank: packRank(place, query, score) + later, distM: near ? haversineM(near, at) : 0 });
  };
  for (const s of RAIL_STATIONS) add(s.name, s.point, "station", "railway", "station");
  for (const s of stops) {
    if (s.bus) add(s.name, [s.lon, s.lat], "other", "highway", "bus_stop", 5);
    else if (s.ferry) add(s.name, [s.lon, s.lat], "station", "amenity", "ferry_terminal");
    else add(s.name, [s.lon, s.lat], "station", "railway", "station");
  }
  for (const d of docks) add(d.name, d.at, "bike", "amenity", "bicycle_rental");
  return found;
}

const isStop = (p: Place) => p.kind === "station" || p.osm_value === "bus_stop" || p.osm_value === "bicycle_rental" || p.kind === "bike";
const bare = (name: string) => words(name).filter((w) => w !== "station" && w !== "metro").join(" ");

/** Home, Work and the saved places kept on this device, and the recent places, named by `query`. */
export function savedMatches(query: readonly string[], near: LonLat | null): Found[] {
  const found: Found[] = [];
  const dist = (p: LonLat) => (near ? haversineM(near, p) : 0);
  // The account's Home while signed in (never the device's own, which is not merged in silently: lib/myGo.ts), and
  // the device's signed out.
  const home = readStartMyGo().myGo.home;
  const homeWord = t("Home");
  if (home && (matchScore(query, homeWord) || matchScore(query, home.label))) {
    found.push({ place: { name: home.label || homeWord, label: homeWord, lon: home.point[0], lat: home.point[1], kind: "home" }, rank: 0, distM: dist(home.point) });
  }
  for (const saved of favoritesCopy()) {
    if (matchScore(query, saved.label) || (saved.work && matchScore(query, t("Work")))) {
      found.push({ place: { name: saved.label, label: saved.label, lon: saved.point[0], lat: saved.point[1], kind: saved.work ? "work" : "favorite" }, rank: 0, distM: dist(saved.point) });
    }
  }
  for (const recent of readRecentPlaces()) {
    if (matchScore(query, recent.name) || matchScore(query, recent.label)) found.push({ place: recent, rank: 1, distM: dist([recent.lon, recent.lat]) });
  }
  return found;
}

/** The places this phone finds for `query` with no signal, best first; none where nothing matches. Never throws. */
export async function searchOffline(query: string, near: LonLat | null | undefined, store?: PackStore): Promise<Place[]> {
  try {
    const asked = words(query);
    if (!asked.length) return [];
    const spot = near ?? null;
    const found = savedMatches(asked, spot);
    // The kept squares round the spot; more of those kept only where these name nothing.
    for (const ground of groundsForSearch(spot)) {
      const pack = await openForPlan(ground, store);
      const named = pack ? packMatches(pack.graph as CorridorGraph & PackPlaces, asked, spot) : [];
      found.push(...named);
      if (named.length) break;
    }
    found.push(...(await stopMatches(asked, spot).catch(() => [])));
    found.sort((a, b) => a.rank - b.rank || a.distM - b.distM);
    const seen = new Set<string>();
    const out: Place[] = [];
    for (const { place } of found) {
      const key = `${place.name.toLowerCase()}|${place.lon.toFixed(3)},${place.lat.toFixed(3)}`;
      if (seen.has(key)) continue;
      // One station, dock or stop, from the maps' places and the stops' own list.
      if (isStop(place) && out.some((o) => o.kind === place.kind && bare(o.name) === bare(place.name) && haversineM([o.lon, o.lat], [place.lon, place.lat]) <= SAME_STATION_M)) continue;
      seen.add(key);
      out.push(place);
      if (out.length >= OFFLINE_RESULTS) break;
    }
    return out;
  } catch {
    return [];
  }
}
