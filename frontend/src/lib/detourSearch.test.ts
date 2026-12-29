import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ASK_TIME_LIMIT_MS } from "./api.ts";
import {
  DETOUR_CHOICES,
  DETOUR_SUMMARY,
  SEARCH_TOO_SHORT,
  detourFindingSaid,
  detourLettered,
  findDetour,
  kindForQuery,
  mergeCandidates,
  repairNearestPlaces,
  roundedBias,
  searchedPlaces,
  type DetourDeps,
} from "./detourSearch.ts";
import { detourShowName, detourShownSaid, frameAround, rideOpenPadding } from "./showOnMap.ts";
import type { FoodPlace } from "./food.ts";
import type { GeoResult, Place } from "./geocode.ts";
import type { LonLat } from "./geo.ts";
import type { NearestPlace } from "./nearest.ts";
import type { RepairPlace } from "./repair.ts";
import type { WaterPoint } from "./waterRestrooms.ts";

const HERE: LonLat = [-77.0365, 38.8977];
const near = (east: number): LonLat => [HERE[0] + east / 86_700, HERE[1]];

const FOOD: FoodPlace[] = [
  { id: "n1", lon: near(300)[0], lat: HERE[1], kind: "r", name: "Pizza Place", cuisine: ["pizza"] },
  { id: "n2", lon: near(100)[0], lat: HERE[1], kind: "c", name: "Bean", cuisine: ["coffee_shop"] },
  { id: "n3", lon: near(900)[0], lat: HERE[1], kind: "r", name: "Crab Shack", cuisine: ["seafood"] },
];
const REPAIR: RepairPlace[] = [
  { id: "n10", kind: "stand", lon: near(200)[0], lat: HERE[1], kit: "pt", fee: "no" },
  { id: "n11", kind: "shop", lon: near(500)[0], lat: HERE[1], name: "Spokes" },
];
const WATER: WaterPoint[] = [{ id: "n20", lon: near(50)[0], lat: HERE[1], water: "p" } as WaterPoint];

const geoPlace = (name: string, east: number, extra: Partial<Place> = {}): Place => ({
  name,
  label: `${name}, 1 Main St, Washington`,
  lon: near(east)[0],
  lat: HERE[1],
  kind: "house",
  osm_key: "shop",
  osm_value: "supermarket",
  ...extra,
});

/** Stand-ins: the riding distance is the straight one east, times 1.2; every call is kept. */
function deps(over: Partial<DetourDeps> = {}) {
  const asked: { geocode: Array<{ query: string; near: LonLat | undefined }>; request: NearestPlace[][] } = { geocode: [], request: [] };
  const d: DetourDeps = {
    here: HERE,
    water: async () => WATER,
    food: async () => FOOD,
    repair: async () => REPAIR,
    campsites: async () => null,
    geocode: async (query, at) => {
      asked.geocode.push({ query, near: at });
      return { ok: true, places: [geoPlace("Safeway", 400)], attribution: [] };
    },
    request: async (_from, places) => {
      asked.request.push([...places]);
      return {
        ok: true,
        answer: { by: "riding", places: places.map((p) => ({ distance_m: Math.abs(p.point[0] - HERE[0]) * 86_700 * 1.2, time_s: 60 })) },
      };
    },
    now: () => new Date("2026-10-24T12:00:00-04:00"),
    ...over,
  };
  return { d, asked };
}

test("Detour offers water, restroom, food, repair and campsites, and says so on its button", () => {
  assert.deepEqual(
    DETOUR_CHOICES.map((c) => c.kind),
    ["water", "restroom", "food", "repair", "camp"],
  );
  assert.equal(DETOUR_SUMMARY, "Water, restroom, food, repair, campsite or search");
});

test("words for a button are that button; food's general words are Food; anything else is a search", () => {
  assert.equal(kindForQuery("Bathroom"), "restroom");
  assert.equal(kindForQuery(" water "), "water");
  assert.equal(kindForQuery("pump"), "repair");
  assert.equal(kindForQuery("lunch"), "food");
  assert.equal(kindForQuery("anything"), null);
  assert.equal(kindForQuery("pizza"), null);
  assert.equal(kindForQuery(""), null);
});

test("Food lists the three nearest places to eat by bike", async () => {
  const { d } = deps();
  const out = await findDetour(d, { kind: "food" });
  assert.equal(out.found?.kind, "food");
  assert.equal(out.found?.heading, "Nearest places to eat");
  assert.deepEqual(
    out.found?.items.map((i) => i.place.title),
    ["Bean", "Pizza Place", "Crab Shack"],
  );
  assert.match(out.said, /^The 3 nearest places to eat by bike, nearest first\. Bean: /);
});

test("Repair lists stands and shops together, each with its kit or hours", async () => {
  const { d } = deps();
  const out = await findDetour(d, { kind: "repair" });
  assert.equal(out.found?.heading, "Nearest repair stands and bike shops");
  assert.deepEqual(
    out.found?.items.map((i) => i.place.title),
    ["Repair stand", "Bike shop, Spokes"],
  );
  assert.deepEqual(out.found?.items[0].place.details, ["Pump and tools.", "Free."]);
});

test("water still goes through the nearest search", async () => {
  const { d } = deps();
  const out = await findDetour(d, { kind: "water" });
  assert.equal(out.found?.kind, "water");
  assert.equal(out.found?.items.length, 1);
});

test("a search matches food and the place search together, measured by bike", async () => {
  const { d, asked } = deps({
    geocode: async (query, at) => {
      asked.geocode.push({ query, near: at });
      return { ok: true, places: [geoPlace("Pizza Palace", 600, { osm_key: "amenity", osm_value: "restaurant" })], attribution: [] };
    },
  });
  const out = await findDetour(d, { query: "  pizza " });
  assert.equal(out.found?.kind, "search");
  assert.equal(out.found?.heading, "Nearest matches for “pizza”");
  assert.deepEqual(
    out.found?.items.map((i) => i.place.title),
    ["Pizza Place", "Pizza Palace"],
  );
  assert.equal(asked.geocode[0].query, "pizza");
  // The place search gets the rider's point rounded, never the fix itself.
  assert.deepEqual(asked.geocode[0].near, roundedBias(HERE));
  assert.notDeepEqual(asked.geocode[0].near, HERE);
  assert.match(out.said, /^The 2 nearest matches for “pizza” by bike/);
});

test("a name or shop not in the food list is found by the place search", async () => {
  const { d } = deps();
  const out = await findDetour(d, { query: "grocery" });
  assert.deepEqual(
    out.found?.items.map((i) => i.place.title),
    ["Safeway"],
  );
  assert.deepEqual(out.found?.items[0].place.details, ["Shop.", "1 Main St, Washington."]);
});

test("a button's word typed in the box asks no place search", async () => {
  const { d, asked } = deps();
  const out = await findDetour(d, { query: "restroom" });
  assert.equal(asked.geocode.length, 0);
  assert.equal(out.found, undefined);
  assert.match(out.said, /restroom/i);
  assert.equal(detourFindingSaid({ query: "restroom" }), "Finding the nearest restrooms.");
  assert.equal(detourFindingSaid({ query: "tacos" }), "Searching for “tacos”.");
});

test("a kind of place is the server's nearest of it, by bike, with nothing only named for it", async () => {
  const d = deps({
    food: async () => [{ ...FOOD[0], name: "Barbara's" }],
    geocode: async () => ({ ok: true, places: [geoPlace("Far Bar", 700, { of_kind: true }), geoPlace("Near Bar", 90, { of_kind: true }), geoPlace("Bar Street", 10)], attribution: [] }),
  }).d;
  assert.deepEqual((await findDetour(d, { query: "bar" })).found?.items.map((i) => i.place.title), ["Near Bar", "Far Bar"]);
  // A food word keeps Find food's places beside them, "near me" or not.
  const cafes = deps({ geocode: async () => ({ ok: true, places: [geoPlace("New Cafe", 200, { of_kind: true })], attribution: [] }) }).d;
  assert.deepEqual((await findDetour(cafes, { query: "coffee near me" })).found?.items.map((i) => i.place.title), ["Bean", "New Cafe"]);
});

test("an unnamed restroom is called one once, and a named one still says what it is", () => {
  const toilet = { osm_key: "amenity", osm_value: "toilets", of_kind: true };
  const found = searchedPlaces([geoPlace("Restroom", 10, { ...toilet, label: "Restroom" }), geoPlace("Lodge", 20, { ...toilet, label: "Lodge" })]);
  assert.deepEqual(found.map((p) => [p.title, p.details]), [["Restroom", []], ["Lodge", ["Restroom."]]]);
});

test("a button's words are read as every search box reads them", () => {
  for (const [typed, kind] of [["nearest restroom", "restroom"], ["restroom near me", "restroom"], ["baño", "restroom"], ["water fountains", "water"], ["bike repair nearby", "repair"], ["lunch near me", "food"], ["closest campground", "camp"]] as const) {
    assert.equal(kindForQuery(typed), kind, typed);
  }
  for (const typed of ["pharmacy", "restroom in Bethesda", "Water Street", "grocery"]) assert.equal(kindForQuery(typed), null, typed);
});

const camp = (id: string, miles: number, notTonight = false, hikerBiker = false): NearestPlace => ({
  id,
  kind: "water",
  // The stand-in request's riding distance is 1.2 times the straight one.
  point: near((miles * 1609.344) / 1.2),
  title: id,
  details: [],
  ...(notTonight ? { notTonight: "Reservation required." } : {}),
  ...(hikerBiker ? { hikerBiker } : {}),
});

test("the words for a campsite ask for one, and nothing goes to the place search", async () => {
  for (const word of ["campsite", "Campsites", "camp", "camping", "campground", "campgrounds", "tent", "camp site", "camp sites", "hiker-biker", "Hiker biker", "tents", "camp ground", "camp grounds", "hiker-biker campsite", "hiker biker campsites", "campsites near me", "nearest campground", "the nearest camp site"]) {
    assert.equal(kindForQuery(word), "camp", word);
  }
  for (const name of ["Camp Springs", "Camping World", "Camp David", "campsite road", "Tent City", "nearest", "near me", "Hiker Biker Trail", "camp springs near me"]) {
    assert.notEqual(kindForQuery(name), "camp", name);
  }
  const { d, asked } = deps({ campsites: async () => [camp("Near", 1)] });
  const out = await findDetour(d, { query: "campsite" });
  assert.equal(asked.geocode.length, 0);
  assert.equal(out.found?.kind, "camp");
  assert.equal(out.found?.heading, "Nearest campsites");
  assert.match(out.said, /^Campsites, nearest first\. Near: 1\.0 mi/);
  assert.equal(detourFindingSaid({ query: "camping" }), "Finding campsites.");
});

test("a campsite to book is listed, but counts as 10 mi farther than one to stop at tonight", async () => {
  const shown = async (...sites: NearestPlace[]) => (await findDetour(deps({ campsites: async () => sites }).d, { query: "camp" })).found?.items.map((i) => i.place.title);
  assert.deepEqual(await shown(camp("Booked", 1, true), camp("A", 3), camp("B", 5), camp("C", 9)), ["A", "B", "C"]);
  assert.deepEqual(await shown(camp("Booked", 1, true), camp("A", 3), camp("B", 5), camp("C", 13)), ["Booked", "A", "B"], "the third to stop at is too far");
  assert.deepEqual(await shown(camp("Booked", 1, true), camp("Booked too", 2, true)), ["Booked", "Booked too"], "nothing else near");
  const { said } = await findDetour(deps({ campsites: async () => [camp("Booked", 1, true), camp("A", 3)] }).d, { query: "camp" });
  assert.match(said, /Booked: [^.]*\.[^:]*Reservation required\. A: (?!.*Reservation)/, "the voice says which is to book");
  // Many to book close by do not keep the others from being measured at all.
  const booked = Array.from({ length: 9 }, (_, i) => camp(`Booked ${i}`, 1 + i / 10, true));
  assert.deepEqual(await shown(...booked, camp("A", 3), camp("B", 5), camp("C", 9)), ["A", "B", "C"]);
});

test("with no signal the campsites are still listed, by straight line and said so; none to read says so", async () => {
  const offline = { request: async () => ({ ok: false as const, message: "No signal." }) };
  const out = await findDetour(deps({ ...offline, campsites: async () => [camp("Far", 5), camp("Near", 1)] }).d, { query: "tent" });
  assert.deepEqual(out.found?.items.map((i) => i.place.title), ["Near", "Far"]);
  assert.equal(out.shown, "Straight-line distances.");
  assert.match(out.said, /in a straight line.* Straight-line distances\.$/);
  assert.equal((await findDetour(deps().d, { query: "tent" })).said, "Campsites are unavailable for now.");
  assert.equal((await findDetour(deps({ campsites: async () => [] }).d, { query: "tent" })).said, "No campsites found nearby.");
});

test("with no riding distances, hiker-biker sites come before one across the river, but not from far off", async () => {
  // By the C&O near mile 60: the campground over the Potomac is nearer in a straight line and 24.6 mi to ride.
  const across = camp("Across the river", 1.8);
  const [two, seven, far] = [camp("Huckleberry Hill", 2.2, false, true), camp("Next", 7, false, true), camp("Far", 60, false, true)];
  const list = async (request: DetourDeps["request"], ...sites: NearestPlace[]) =>
    (await findDetour(deps({ request, campsites: async () => sites }).d, { query: "campsite" })).found?.items.map((i) => i.place.title);
  const noSignal: DetourDeps["request"] = async () => ({ ok: false, message: "No signal." });
  const noRouter: DetourDeps["request"] = async (from, places) => ({ ok: true, answer: { by: "straight_line", places: places.map(() => ({ distance_m: 1, time_s: null })) } });
  for (const request of [noSignal, noRouter]) {
    assert.deepEqual(await list(request, across, two, seven, far), ["Huckleberry Hill", "Next", "Across the river"]);
  }
  // Many others close by do not crowd them out.
  assert.deepEqual((await list(noSignal, ...Array.from({ length: 20 }, (_, i) => camp(`Other ${i}`, 1)), two))?.[0], "Huckleberry Hill");
  // With riding distances the nearest to ride leads, whatever its kind.
  assert.deepEqual(await list(deps().d.request, across, two), ["Across the river", "Huckleberry Hill"]);
});

test("a campsite load that stalls is given up, so the next search is not kept waiting", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const stalled = findDetour(deps({ campsites: () => new Promise(() => {}) }).d, { query: "campsite" });
  t.mock.timers.tick(ASK_TIME_LIMIT_MS);
  assert.equal((await stalled).said, "Campsites are unavailable for now.");
});

test("no place list that stalls keeps the next search waiting", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const never = () => new Promise<never>(() => {});
  const stalled = deps({ water: never, food: never, repair: never }).d;
  for (const [ask, said] of [
    [{ kind: "water" }, /unavailable/],
    [{ kind: "restroom" }, /unavailable/],
    [{ kind: "food" }, /unavailable/],
    [{ kind: "repair" }, /unavailable/],
    [{ query: "ethiopian" }, /Safeway/],
  ] as const) {
    let out = "still searching";
    void findDetour(stalled, ask).then(({ said }) => (out = said));
    await new Promise((r) => setImmediate(r));
    t.mock.timers.tick(ASK_TIME_LIMIT_MS);
    await new Promise((r) => setImmediate(r));
    assert.match(out, said, JSON.stringify(ask));
  }
});

test("too short a search asks nothing", async () => {
  const { d, asked } = deps();
  const out = await findDetour(d, { query: "ab" });
  assert.equal(out.said, SEARCH_TOO_SHORT);
  assert.equal(asked.geocode.length + asked.request.length, 0);
});

test("a place search that fails says why when nothing else matched, and is not needed when food did", async () => {
  const failing = async (): Promise<GeoResult> => ({ ok: false, status: 429 });
  const { d } = deps({ geocode: failing });
  assert.equal((await findDetour(d, { query: "Safeway" })).said, "The place search is busy; try again in a moment.");
  const out = await findDetour(d, { query: "coffee" });
  assert.deepEqual(
    out.found?.items.map((i) => i.place.title),
    ["Bean"],
  );
});

test("'anything' is not every food place, and the list carries no search credit (it is in Help)", async () => {
  const { d } = deps({
    geocode: async () => ({ ok: true, places: [geoPlace("Safeway", 400)], attribution: ["Photon, OpenStreetMap"] }),
  });
  const out = await findDetour(d, { query: "anything" });
  assert.deepEqual(
    out.found?.items.map((i) => i.place.title),
    ["Safeway"],
  );
  assert.equal(out.found && "attribution" in out.found, false);
});

test("a rounded point outside the map's area is not sent", () => {
  assert.equal(roundedBias([-100, 40]), undefined);
});

test("nothing matching says so", async () => {
  const { d } = deps({ geocode: async () => ({ ok: true, places: [], attribution: [] }) });
  assert.equal((await findDetour(d, { query: "zzzz" })).said, "Nothing near you matches “zzzz”.");
});

test("food that will not load says so", async () => {
  const { d } = deps({ food: async () => null, repair: async () => null });
  assert.match((await findDetour(d, { kind: "food" })).said, /places to eat are unavailable/);
  assert.match((await findDetour(d, { kind: "repair" })).said, /Repair stands and bike shops are unavailable/);
});

test("a searched place the food list already has is listed once, with the food list's words", () => {
  const food: NearestPlace[] = [{ id: "n1", kind: "water", point: near(300), title: "Pizza Place", details: ["Restaurant: pizza."] }];
  const searched = searchedPlaces([geoPlace("Pizza Place", 300.2), geoPlace("Other", 50)]);
  const merged = mergeCandidates(food, searched);
  assert.deepEqual(
    merged.map((p) => p.id),
    ["n1", searched[1].id],
  );
});

test("a searched place outside the map's area is left out", () => {
  assert.equal(searchedPlaces([{ ...geoPlace("Far", 0), lon: -100, lat: 40 }]).length, 0);
});

test("repair places are titled as Go's Repair list titles them", () => {
  const [stand, shop] = repairNearestPlaces(REPAIR, new Date());
  assert.equal(stand.title, "Repair stand");
  assert.equal(shop.title, "Bike shop, Spokes");
});

test("the places found are lettered A, B, C on the map, as their rows, each pin named as the planner's", async () => {
  const { d } = deps();
  const outcome = await findDetour(d, { kind: "food" });
  const pins = detourLettered(outcome.found ?? null);
  assert.ok(pins);
  assert.deepEqual(
    pins.map((p) => p.letter),
    ["A", "B", "C"],
  );
  assert.deepEqual(pins[0], { letter: "A", point: near(100), name: "A: Bean, 390 ft (120 m)" });
  // Nothing found, or no list: no pins.
  assert.equal(detourLettered(null), null);
  assert.equal(detourLettered({ kind: "water", heading: "Nearest water", items: [] }), null);
});

test("a row's Show on map is named as Find food's, and says what it shows", async () => {
  const { d } = deps();
  const items = (await findDetour(d, { kind: "food" })).found?.items ?? [];
  assert.equal(detourShowName(items[1], 1), "Show on map: Pizza Place, marker B");
  assert.equal(detourShownSaid(items[1], 1), "Showing Pizza Place on the map, marker B.");
});

test("Show on map frames the place and the rider together", () => {
  assert.deepEqual(frameAround([near(300), HERE]), [HERE, near(300)]);
  const north: LonLat = [HERE[0], HERE[1] + 0.01];
  assert.deepEqual(frameAround([HERE, north, near(-100)]), [
    [near(-100)[0], HERE[1]],
    [HERE[0], north[1]],
  ]);
  assert.deepEqual(frameAround([HERE]), [HERE, HERE]);
});

test("Show on map's padding keeps the place clear of the ride's card, its side buttons and its bottom panel", () => {
  const map = { top: 0, bottom: 844, left: 0, right: 390 };
  // The card down to 215, the bottom panel from 770, the side buttons from 320: room over the place for its pin.
  assert.deepEqual(rideOpenPadding(map, { top: 215, bottom: 770, left: 0, right: 390 }, { top: 230, bottom: 760, left: 320, right: 378 }), {
    top: 275,
    bottom: 104,
    left: 40,
    right: 100,
  });
  // Nothing measured: the map's own edges, with the same room.
  assert.deepEqual(rideOpenPadding(map, null, null), { top: 60, bottom: 30, left: 40, right: 30 });
  // Large text's card on a short screen: the paddings shrink together, 120 px of map kept.
  const short = rideOpenPadding({ top: 0, bottom: 600, left: 0, right: 390 }, { top: 420, bottom: 560, left: 0, right: 390 }, null);
  assert.ok(600 - short.top - short.bottom >= 120);
  assert.ok(short.top > short.bottom);
});

test("Ride mode and Roam letter their found places on the map, each row with Show on map first", () => {
  const ride = readFileSync(new URL("../RideMode.tsx", import.meta.url), "utf8");
  const roam = readFileSync(new URL("../RoamMode.tsx", import.meta.url), "utf8");
  for (const src of [ride, roam]) {
    assert.match(src, /detourLettered\((detourList|found)\)/);
    assert.match(src, /<strong[^>]*>\{placeLetter\(i\)\}\.<\/strong>/);
    assert.match(src, /<span className="actions">\s*<button type="button" className="secondary" aria-label=\{detourShowName\(item, i\)\}/);
    // Following stops until Where am I? or the idle recentre brings it back.
    assert.match(src, /onFollow\(false\);\s*onShowPlace\??\.?\(item\.place\.point\);/);
  }
  // A ride's pins: while Detour is open, or after Show on map, and only from its list.
  assert.match(ride, /const lettered = detourOpen \|\| detourPinsKept \? detourLetters : null;/);
  // Kept only until the list changes or another menu opens: no stale row index, no pins left behind.
  assert.match(ride, /useEffect\(\(\) => \{\s*shownRow\.current = null;\s*setDetourPinsKept\(false\);\s*if \(!detourOpenRef\.current\) setDetourKind\(null\);\s*\}, \[detourList\]\);/);
  assert.match(ride, /if \(!dockOpen && !menu311 && !moreOpen\) return;\s*shownRow\.current = null;\s*setDetourKind\(null\);\s*setDetourPinsKept\(false\);/);
  // Where each place falls along the route is worked out per list, not per fix.
  assert.match(ride, /const detourAlong = useMemo\([\s\S]{0,120}snap\(model, item\.place\.point\)[\s\S]{0,40}\[detourList, model\]\);/);
  const app = readFileSync(new URL("../App.tsx", import.meta.url), "utf8");
  assert.match(app, /lettered=\{riding \? \(rideView\?\.lettered \?\? null\) : roaming && roamLettered \? roamLettered\.places : lettered\}/);
  // The follow camera keeps the map while following: the pins are not framed over it.
  const view = readFileSync(new URL("../MapView.tsx", import.meta.url), "utf8");
  assert.match(view, /if \(!callbacks\.current\.follow\) frameLettered\(map, props\.lettered\);/);
});

test("Ride mode and Roam both use the shared Detour search and its box", () => {
  for (const file of ["../RideMode.tsx", "../RoamMode.tsx"]) {
    const src = readFileSync(new URL(file, import.meta.url), "utf8");
    assert.match(src, /DETOUR_CHOICES\.map/);
    assert.match(src, /className="detour-search"/);
    assert.match(src, /<label htmlFor=\{`\$\{detourId\}-search`\}>/);
  }
});
