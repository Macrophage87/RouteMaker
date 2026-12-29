/**
 * Food words in the search box (Stephen 2026-11-09: "Is it possible for the search box to also do a more general search
 * like "grocery stores" or "tacos"?"). The place search finds places by name, so "tacos" found only places named Taco;
 * the Eat sheet's places (amenity-data/food.json, lib/food.ts) know each one's cuisine. A query that is a word for food
 * ("tacos", "pizza", "coffee", "crab", "chinese food", "lunch") lists the places to eat that match it, nearest first,
 * ahead of the place search's rows by name, as Ride's Detour box does (lib/detourSearch.ts). A name or an address
 * ("Safeway", "Satay Club") is a place search only, as before. Other kinds of place are the server's
 * (src/core/place_kinds.py), which has no cuisines. No new control: the same box, the same rows.
 *
 * Plain data in, plain data out, so node --test runs all of it; the box is PlaceSearch.tsx.
 */
import { ALL_FOOD_WORDS, CUISINE_WORDS, FOOD_SYNONYMS, foodKindText, singulars, foodTerms, matchesFood, normaliseQuery, type FoodKind, type FoodPlace } from "./food.ts";
import { haversineM, type LonLat } from "./geo.ts";
import type { Place } from "./geocode.ts";
import { kindPhrase } from "./placeKinds.ts";

/** How many places to eat lead the list: the rest of the box's rows still show under them. */
export const FOOD_ROWS = 5;

/** Words for food in general that mean more than food in a place search ("all", "anything"). */
const NOT_ONLY_FOOD = new Set(["all", "any", "anything", "everything"]);
/** Words after a cuisine that only say "a place for it": "chinese food", "pizza places", "taco spot". */
const PLACE_TAILS = ["food", "restaurant", "restaurants", "place", "places", "spot", "spots", "shop", "shops", "joint", "joints"];

/** Cuisine words that name other things as often in a place search: "Apple" is a store, "regional" a hospital or a park. */
const NOT_FOOD_HERE = new Set(["apple", "apples", "international", "regional", "american", "market", "farm"]);

const isCuisine = (words: string): boolean =>
  !NOT_FOOD_HERE.has(words) && (CUISINE_WORDS.has(words) || singulars(words).some((w) => w in FOOD_SYNONYMS || CUISINE_WORDS.has(w)));

/** The food words a query is, as Find food reads them ("chinese food" is "chinese"), or null for a name or an address. */
export function foodWords(query: string): string | null {
  const q = kindPhrase(normaliseQuery(query));
  if (!q) return null;
  if (ALL_FOOD_WORDS.has(q)) return NOT_ONLY_FOOD.has(q) ? null : q;
  // "coffee shops" is "coffee", which finds every cafe, as "pizza places" is "pizza".
  for (const tail of PLACE_TAILS) {
    if (q.endsWith(` ${tail}`)) {
      const head = q.slice(0, -tail.length - 1);
      if (isCuisine(head)) return head;
    }
  }
  return isCuisine(q) ? q : null;
}

/** The OSM tag each kind of place to eat is mapped with (scripts/build_food.py), so the row's type is "Food and drink". */
const KIND_TAG: Record<FoodKind, [string, string]> = {
  r: ["amenity", "restaurant"],
  f: ["amenity", "fast_food"],
  c: ["amenity", "cafe"],
  i: ["amenity", "ice_cream"],
  p: ["amenity", "pub"],
  b: ["amenity", "biergarten"],
  fc: ["amenity", "food_court"],
  fs: ["shop", "farm"],
  m: ["amenity", "marketplace"],
  g: ["shop", "supermarket"],
};

const OSM_TYPE = { n: "N", w: "W", r: "R" } as const;

/** A place to eat as a search row: its name, and what it is ("Restaurant: mexican") where the label says where. */
export function foodPlaceRow(place: FoodPlace): Place {
  const [key, value] = KIND_TAG[place.kind];
  const type = OSM_TYPE[place.id.charAt(0) as keyof typeof OSM_TYPE];
  const id = Number(place.id.slice(1));
  return {
    name: place.name,
    label: `${place.name}, ${foodKindText(place)}`,
    lon: place.lon,
    lat: place.lat,
    kind: "food",
    osm_type: type ?? null,
    osm_id: type && Number.isSafeInteger(id) ? id : null,
    osm_key: key,
    osm_value: value,
  };
}

/**
 * The places to eat a food word finds, nearest `near` first, at most FOOD_ROWS; none for a query that is not a food
 * word, before the places have loaded, or with no point to measure from.
 */
export function foodRows(query: string, places: readonly FoodPlace[] | null, near: LonLat | undefined): Place[] {
  const words = foodWords(query);
  if (words === null || !places || !near) return [];
  const terms = foodTerms(words);
  return places
    .filter((p) => matchesFood(p, terms))
    .map((p) => ({ p, m: haversineM(near, [p.lon, p.lat]) }))
    .sort((a, b) => a.m - b.m)
    .slice(0, FOOD_ROWS)
    .map(({ p }) => foodPlaceRow(p));
}

/** The place search's rows without those that are a place to eat already listed (the same name within 50 m, 165 ft). */
export function withoutFoodRows(found: readonly Place[], food: readonly Place[]): Place[] {
  const same = (a: Place, b: Place) =>
    normaliseQuery(a.name) === normaliseQuery(b.name) && haversineM([a.lon, a.lat], [b.lon, b.lat]) < 50;
  return found.filter((f) => !food.some((p) => same(p, f)));
}

/**
 * The rows to list: the places to eat with the server's nearest of that kind (a bakery it has and food.json does not),
 * nearest `near` first, then the rest as they come.
 */
export function withFoodRows(found: readonly Place[], food: readonly Place[], near: LonLat | undefined): Place[] {
  if (food.length === 0 || !near) return [...food, ...found];
  const away = (p: Place) => haversineM(near, [p.lon, p.lat]);
  return [...[...food, ...found.filter((p) => p.of_kind)].sort((a, b) => away(a) - away(b)), ...found.filter((p) => !p.of_kind)];
}
