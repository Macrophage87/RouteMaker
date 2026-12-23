/**
 * Find food's places (lib/food.ts) from the map cells (lib/cellStore.ts, loaded on first use), for the Eat sheet,
 * Ride's Detour and Roam menus, the tapped spot's card and the search box's food words (lib/placeFood.ts): the squares
 * near the rider or along the route, widening until enough match, and the whole map only when nothing nearer does.
 * Each answers null when the places could not be had.
 */
import type { CellStore } from "../lib/cellStore.ts";
import { foodTerms, parseFood, searchFood, type FoodPlace, type FoodResult, type FoodSearch } from "../lib/food.ts";
import type { LonLat } from "../lib/geo.ts";
import { NEAREST_CANDIDATES } from "../lib/nearest.ts";

type Cells = Pick<CellStore, "rows" | "nearest">;
const pageCells = (): Promise<Cells> => import("../lib/cellStore.ts").then((m) => m.mapCells);
const FOOD = ["food"];

export interface FoodFound {
  /** Nearest (or least detour) first, with nothing left out before the last of them. */
  results: FoodResult[];
  /** How many match in all; null when that is not known, as for a word that has only been looked for near by. */
  total: number | null;
  /** The map has no places to eat yet. */
  empty: boolean;
}

/** At least `want` results, where there are so many. */
export async function findFood(search: FoodSearch, want: number, cells = pageCells): Promise<FoodFound | null> {
  const matches = (rows: unknown[], m: number) => searchFood(parseFood(rows), search).filter((r) => (r.detour?.offM ?? r.fromCentreM) <= m);
  const store = await cells().catch(() => null);
  if (!store) return null;
  if (search.scope === "view" && search.bounds) {
    const got = await store.rows(FOOD, search.bounds, undefined, true);
    const results = matches(got.rows, Infinity);
    return got.complete ? { results, total: results.length, empty: got.count === 0 } : null;
  }
  const got = await store.nearest(FOOD, search.route?.line ?? [search.centre], (rows, m) => matches(rows, m).length >= want);
  const results = matches(got.rows, got.m);
  if (!got.complete && results.length === 0) return null;
  const known = got.complete && (got.all || foodTerms(search.query).all);
  return { results, total: known ? (got.all ? results.length : got.count) : null, empty: got.complete && got.count === 0 };
}

/** The places a query finds nearest `from` (every place for ""): enough to rank by bike, or more. */
export async function foodNear(from: LonLat, query: string, cells = pageCells): Promise<FoodPlace[] | null> {
  const found = await findFood({ query, scope: "near", bounds: null, centre: from, route: null }, NEAREST_CANDIDATES, cells);
  return found && found.results.map((r) => r.place);
}

/** Every place within `metres` of `from`, and some past it. */
export async function foodWithin(from: LonLat, metres: number, cells = pageCells): Promise<FoodPlace[] | null> {
  const got = await cells().then((store) => store.nearest(FOOD, [from], (_, m) => m >= metres)).catch(() => null);
  return got?.complete ? parseFood(got.rows) : null;
}
