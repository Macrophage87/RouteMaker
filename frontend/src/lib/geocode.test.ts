// Place search and place names: what is asked of the API, how often, and what
// a pick does to the plan. Properties, not sentences.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  COVERS_LINE,
  GeoGate,
  MAX_QUERY_CHARS,
  MIN_QUERY_CHARS,
  NAME_DEBOUNCE_MS,
  PlaceNamer,
  PlaceSearchRunner,
  RETRY_CAP_MS,
  SEARCH_DEBOUNCE_MS,
  FAILED_RETRY_MS,
  RETRY_CLOCK_SLACK_MS,
  RETRY_FLOOR_MS,
  applyPlace,
  choicesFor,
  coordinatesText,
  defaultChoice,
  fetchPlaces,
  normalQuery,
  placeKey,
  displayedPlaces,
  comboboxKey,
  choiceInForce,
  nameSender,
  placeFromSearch,
  searchBiasPoint,
  startBiasPoint,
  namesCityOutside,
  namesQuery,
  nameFit,
  nearestFirst,
  hasStreetAddress,
  nothingFoundText,
  placeDistance,
  placeRowLine,
  type ViewBounds,
  searchSender,
  searchView,
  placeEffect,
  placeType,
  reverseUrl,
  searchUrl,
  type GeoResult,
  type Place,
  type Timers,
} from "./geocode.ts";
import { COVERAGE_BBOX, MAX_POINTS, setCoverageAreas, type LonLat } from "./geo.ts";
import { decodePlan, encodePlan } from "./planHash.ts";
import { loadLanguage, setLanguageForTest, t } from "./i18n.ts";
import { readFileSync } from "node:fs";

class FakeTimers implements Timers {
  now = 0;
  private id = 1;
  private pending = new Map<number, { at: number; fn: () => void }>();
  delays: number[] = [];
  set = (fn: () => void, ms: number) => {
    this.delays.push(ms);
    const id = this.id++;
    this.pending.set(id, { at: this.now + ms, fn });
    return id;
  };
  clear = (handle: unknown) => {
    this.pending.delete(handle as number);
  };
  /** How many timers are set and not yet fired or cleared. */
  count(): number {
    return this.pending.size;
  }
  async advance(ms: number) {
    const until = this.now + ms;
    for (;;) {
      const due = [...this.pending.entries()].filter(([, t]) => t.at <= until).sort((a, b) => a[1].at - b[1].at)[0];
      if (!due) break;
      this.pending.delete(due[0]);
      this.now = due[1].at;
      due[1].fn();
      await flush();
    }
    this.now = until;
    await flush();
  }
}

async function flush() {
  for (let i = 0; i < 8; i += 1) await Promise.resolve();
}

/** A fake API: each call waits for the test to answer it. */
function fakeSend<T>() {
  const calls: Array<{ arg: T; answer: (r: GeoResult) => void }> = [];
  let inFlight = 0;
  let maxInFlight = 0;
  const send = (arg: T) =>
    new Promise<GeoResult>((resolve) => {
      inFlight += 1;
      maxInFlight = Math.max(maxInFlight, inFlight);
      calls.push({
        arg,
        answer: (r) => {
          inFlight -= 1;
          resolve(r);
        },
      });
    });
  return { calls, send, maxInFlight: () => maxInFlight };
}

const PLACE: Place = { name: "Union Station", label: "Union Station, Washington", lon: -77.0065, lat: 38.8973, kind: "house" };
const found = (...places: Place[]): GeoResult => ({ ok: true, places, attribution: ["© OpenStreetMap contributors"] });

// --- the URLs -----------------------------------------------------------------

test("a search asks this site's API for the query, the count and the bias only", () => {
  const url = new URL(searchUrl("Lincoln Memorial", [-77.05, 38.89], 4), "http://site.test");
  assert.equal(url.origin, "http://site.test", "a relative URL: the page's own origin, no third party");
  assert.equal(url.pathname, "/api/geocode");
  assert.deepEqual([...url.searchParams.keys()].sort(), ["lat", "limit", "lon", "q"]);
  assert.equal(url.searchParams.get("q"), "Lincoln Memorial");
  assert.equal(Number(url.searchParams.get("lat")), 38.89);
  assert.equal(Number(url.searchParams.get("lon")), -77.05);
  assert.equal(url.searchParams.get("limit"), "4");
});

test("without a bias no point is sent, and a long paste is cut to the API's limit", () => {
  const url = new URL(searchUrl("x".repeat(MAX_QUERY_CHARS + 50)), "http://site.test");
  assert.equal(url.searchParams.has("lat") || url.searchParams.has("lon"), false);
  assert.equal(url.searchParams.get("q")!.length, MAX_QUERY_CHARS);
});

test("a name is asked of /api/reverse for the point", () => {
  const url = new URL(reverseUrl([-77.0869, 38.887]), "http://site.test");
  assert.equal(url.pathname, "/api/reverse");
  assert.deepEqual([Number(url.searchParams.get("lon")), Number(url.searchParams.get("lat"))], [-77.0869, 38.887]);
});

test("a route point's name never asks for an address; Go's tapped spot does", async () => {
  assert.equal(new URL(reverseUrl([-77.0869, 38.887]), "http://site.test").searchParams.has("address"), false);
  assert.equal(new URL(reverseUrl([-77.0869, 38.887], true), "http://site.test").searchParams.get("address"), "true");
  const urls: string[] = [];
  const fetchImpl = async (url: string) => {
    urls.push(url);
    return found();
  };
  await nameSender(new GeoGate(), fetchImpl, true)(A);
  assert.equal(new URL(urls[0], "http://site.test").searchParams.get("address"), "true");
});

// --- the answer -----------------------------------------------------------------

function respond(status: number, body: unknown, headers: Record<string, string> = {}) {
  const seen: Array<{ url: string; init: RequestInit }> = [];
  const impl = async (url: string, init: RequestInit) => {
    seen.push({ url, init });
    return new Response(typeof body === "string" ? body : JSON.stringify(body), { status, headers });
  };
  return { impl, seen };
}

test("an answer's places are kept and anything malformed in it is not", async () => {
  const { impl, seen } = respond(200, {
    results: [PLACE, { name: "", label: "x", lon: 1, lat: 2 }, { name: "n", label: "l", lon: "a", lat: 2 }, null],
    attribution: ["© OpenStreetMap contributors, ODbL"],
  });
  const result = await fetchPlaces("/api/geocode?q=union", impl);
  assert.equal(result.ok, true);
  assert.deepEqual(result.ok && result.places, [{ ...PLACE, osm_type: null, osm_id: null, osm_key: null, osm_value: null }]);
  assert.deepEqual(result.ok && result.attribution, ["© OpenStreetMap contributors, ODbL"]);
  assert.equal(seen[0].init.credentials, "same-origin");
});

test("a refusal carries its status and Retry-After; no answer at all is status 0", async () => {
  const busy = await fetchPlaces("/api/geocode?q=a", respond(429, { error: "slow" }, { "Retry-After": "2" }).impl);
  assert.deepEqual(busy, { ok: false, status: 429, retryAfterS: 2 });
  const down = await fetchPlaces("/api/geocode?q=a", respond(502, { error: "down" }).impl);
  assert.equal(!down.ok && down.status, 502);
  const html = await fetchPlaces("/api/geocode?q=a", respond(200, "<html>").impl);
  assert.equal(html.ok, false);
  const offline = await fetchPlaces("/api/geocode?q=a", async () => {
    throw new TypeError("offline");
  });
  assert.deepEqual(offline, { ok: false, status: 0 });
});

// --- one at a time --------------------------------------------------------------

test("the gate runs one request at a time, and a search goes before names waiting", async () => {
  const gate = new GeoGate();
  const order: string[] = [];
  let release!: () => void;
  const first = gate.run(() => new Promise<void>((r) => (release = r)).then(() => void order.push("name 1")));
  const name2 = gate.run(async () => void order.push("name 2"));
  const search = gate.run(async () => void order.push("search"), true);
  await flush();
  assert.deepEqual(order, [], "nothing else starts while one is in flight");
  release();
  await Promise.all([first, name2, search]);
  assert.deepEqual(order, ["name 1", "search", "name 2"]);
  assert.equal(gate.idle, true);
});

test("a failed request does not stop the gate", async () => {
  const gate = new GeoGate();
  await assert.rejects(gate.run(async () => Promise.reject(new Error("x"))));
  assert.equal(await gate.run(async () => 7), 7);
});

// --- the typeahead ---------------------------------------------------------------

function searchRig() {
  const timers = new FakeTimers();
  const api = fakeSend<string>();
  const results: Array<[string, GeoResult]> = [];
  const runner = new PlaceSearchRunner({ send: api.send, onResult: (q, r) => results.push([q, r]), timers });
  return { timers, api, results, runner };
}

test("typing is one search, sent once the typing pauses", async () => {
  const { timers, api, runner } = searchRig();
  for (const prefix of ["Uni", "Unio", "Union", "Union S", "Union St"]) {
    runner.request(prefix);
    await timers.advance(SEARCH_DEBOUNCE_MS - 50);
  }
  assert.equal(api.calls.length, 0);
  await timers.advance(50);
  assert.deepEqual(api.calls.map((c) => c.arg), ["Union St"]);
});

test(`fewer than ${MIN_QUERY_CHARS} characters are never sent`, async () => {
  const { timers, api, runner } = searchRig();
  runner.request("U");
  runner.request("Un ");
  await timers.advance(SEARCH_DEBOUNCE_MS * 4);
  assert.equal(api.calls.length, 0);
});

test("one search in flight; what was typed meanwhile is sent next, and only the latest", async () => {
  const { timers, api, runner, results } = searchRig();
  runner.request("Penn");
  await timers.advance(SEARCH_DEBOUNCE_MS);
  runner.request("Penn Sta");
  await timers.advance(SEARCH_DEBOUNCE_MS);
  runner.request("Penn Station");
  await timers.advance(SEARCH_DEBOUNCE_MS);
  assert.equal(api.calls.length, 1);
  api.calls[0].answer(found(PLACE));
  await flush();
  assert.deepEqual(results, [], "a superseded answer is not shown");
  assert.deepEqual(api.calls.map((c) => c.arg), ["Penn", "Penn Station"]);
  api.calls[1].answer(found(PLACE));
  await flush();
  assert.deepEqual(results.map(([q]) => q), ["Penn Station"]);
  assert.equal(api.maxInFlight(), 1);
});

test("a busy answer is tried again once, soon, for the latest query", async () => {
  const { timers, api, runner, results } = searchRig();
  runner.request("Purcellville");
  await timers.advance(SEARCH_DEBOUNCE_MS);
  api.calls[0].answer({ ok: false, status: 503, retryAfterS: 5 });
  await flush();
  assert.equal(results.length, 0);
  await timers.advance(RETRY_CAP_MS);
  assert.equal(api.calls.length, 2, "retried within the cap, not after the five seconds asked");
  api.calls[1].answer({ ok: false, status: 503, retryAfterS: 5 });
  await timers.advance(RETRY_CAP_MS * 3);
  assert.equal(api.calls.length, 2, "and only once");
  assert.equal(results.length, 1);
  assert.equal(results[0][1].ok, false);
});

test("clearing the box drops a search not yet sent", async () => {
  const { timers, api, runner } = searchRig();
  runner.request("Baltimore");
  runner.clear();
  await timers.advance(SEARCH_DEBOUNCE_MS * 2);
  assert.equal(api.calls.length, 0);
});

// --- names for points --------------------------------------------------------------

function namerRig() {
  const timers = new FakeTimers();
  const api = fakeSend<LonLat>();
  let changes = 0;
  const namer = new PlaceNamer({ send: api.send, onChange: () => (changes += 1), timers, now: () => timers.now });
  return { timers, api, namer, changes: () => changes };
}

const A: LonLat = [-77.0502, 38.8893];
const B: LonLat = [-77.0065, 38.8973];
const C: LonLat = [-76.6158, 39.3072];

test("each point is named once, one lookup at a time, after the points settle", async () => {
  const { timers, api, namer } = namerRig();
  namer.want([A, B]);
  await timers.advance(NAME_DEBOUNCE_MS - 1);
  assert.equal(api.calls.length, 0, "not while the points are still changing");
  await timers.advance(1);
  assert.equal(api.calls.length, 1);
  api.calls[0].answer(found({ ...PLACE, name: "Lincoln Memorial" }));
  await flush();
  assert.equal(api.calls.length, 2);
  api.calls[1].answer(found(PLACE));
  await flush();
  assert.equal(namer.name(A)?.name, "Lincoln Memorial");
  assert.equal(namer.name(B)?.name, "Union Station");
  namer.want([A, B]);
  await timers.advance(NAME_DEBOUNCE_MS * 2);
  assert.equal(api.calls.length, 2, "cached");
  assert.equal(api.maxInFlight(), 1);
});

test("a point put back within a few metres keeps its name without a lookup", async () => {
  const { timers, api, namer } = namerRig();
  namer.remember(A, "Lincoln Memorial");
  namer.want([[A[0] + 0.00002, A[1] - 0.00002]]);
  await timers.advance(NAME_DEBOUNCE_MS);
  assert.equal(api.calls.length, 0);
  assert.equal(placeKey(A), placeKey([A[0] + 0.00002, A[1] - 0.00002]));
});

test("a point chosen from search keeps the search's name", async () => {
  const { timers, api, namer, changes } = namerRig();
  namer.remember(C, "Baltimore Penn Station", "Baltimore Penn Station, Baltimore");
  namer.want([C]);
  await timers.advance(NAME_DEBOUNCE_MS);
  assert.equal(api.calls.length, 0);
  assert.deepEqual(namer.name(C), { name: "Baltimore Penn Station", label: "Baltimore Penn Station, Baltimore" });
  assert.ok(changes() >= 1);
});

test("an empty lookup falls back to coordinates and is not asked again", async () => {
  const { timers, api, namer } = namerRig();
  namer.want([B]);
  await timers.advance(NAME_DEBOUNCE_MS);
  api.calls[0].answer(found());
  await flush();
  assert.equal(namer.name(B), undefined);
  namer.want([B]);
  await timers.advance(FAILED_RETRY_MS * 2);
  assert.equal(api.calls.length, 1);
});

test("several failed lookups are each asked again, one at a time", async () => {
  const { timers, api, namer } = namerRig();
  namer.want([A, B, C]);
  await timers.advance(NAME_DEBOUNCE_MS);
  for (let i = 0; i < 3; i += 1) {
    api.calls[i].answer({ ok: false, status: 500 });
    await flush();
  }
  await timers.advance(FAILED_RETRY_MS);
  assert.equal(api.calls.length, 4, "one re-ask in flight at a time");
  for (let i = 3; i < 6; i += 1) {
    api.calls[i].answer(found({ ...PLACE, name: `Place ${i}` }));
    await flush();
  }
  assert.equal(api.calls.length, 6);
  assert.ok(namer.name(A) && namer.name(B) && namer.name(C));
  assert.equal(api.maxInFlight(), 1);
});

test("staggered failures: a later failed point is still asked again (round-2 probe)", async () => {
  const { timers, api, namer } = namerRig();
  namer.want([A, B]);
  await timers.advance(NAME_DEBOUNCE_MS);
  api.calls[0].answer({ ok: false, status: 500 }); // A fails at t0
  await flush();
  assert.equal(api.calls.length, 2);
  await timers.advance(10_000);
  api.calls[1].answer({ ok: false, status: 500 }); // B fails 10 s later
  await flush();
  await timers.advance(FAILED_RETRY_MS - 10_000); // A is due
  assert.equal(api.calls.length, 3, "A asked again");
  api.calls[2].answer(found({ ...PLACE, name: "Lincoln Memorial" }));
  await flush();
  await timers.advance(FAILED_RETRY_MS * 4);
  assert.equal(api.calls.length, 4, "B asked again too");
  assert.deepEqual(api.calls[3].arg, B);
});

test("a retry timer that fires a little early by the page's clock still asks again", async () => {
  // Date.now ran 9 ms slow over the 30 s in the round-2 browser run.
  const timers = new FakeTimers();
  const api = fakeSend<LonLat>();
  const namer = new PlaceNamer({ send: api.send, onChange: () => {}, timers, now: () => timers.now * 0.9997 });
  namer.want([A]);
  await timers.advance(NAME_DEBOUNCE_MS);
  api.calls[0].answer({ ok: false, status: 500 });
  await flush();
  await timers.advance(FAILED_RETRY_MS + 50);
  assert.equal(api.calls.length, 2, "asked when the timer fires, not a floor's wait later");
});

test("while a re-ask is in flight the retry timer does not spin", async () => {
  const { timers, api, namer } = namerRig();
  namer.want([A]);
  await timers.advance(NAME_DEBOUNCE_MS);
  api.calls[0].answer({ ok: false, status: 500 });
  await flush();
  await timers.advance(FAILED_RETRY_MS);
  assert.equal(api.calls.length, 2, "re-asked, and the answer is slow");
  const before = timers.delays.length;
  await timers.advance(5_000);
  assert.equal(timers.delays.length, before, "no timer set while it waits");
});

test("a retry that meets a busy moment gets its own busy retry", async () => {
  const { timers, api, namer } = namerRig();
  namer.want([A]);
  await timers.advance(NAME_DEBOUNCE_MS);
  api.calls[0].answer({ ok: false, status: 429 });
  await flush();
  await timers.advance(RETRY_CAP_MS);
  api.calls[1].answer({ ok: false, status: 500 }); // failed after its busy retry
  await flush();
  await timers.advance(FAILED_RETRY_MS);
  assert.equal(api.calls.length, 3, "asked again after 30 s");
  api.calls[2].answer({ ok: false, status: 429 });
  await flush();
  await timers.advance(RETRY_CAP_MS);
  assert.equal(api.calls.length, 4, "and that re-ask, meeting a busy api, is tried once more");
});

test("the retry timings are the ones written down", () => {
  assert.equal(RETRY_CLOCK_SLACK_MS, 250);
  assert.equal(RETRY_FLOOR_MS, 250);
});

test("a failed lookup shows coordinates, then is asked again later, not for the session", async () => {
  const { timers, api, namer } = namerRig();
  namer.want([A]);
  await timers.advance(NAME_DEBOUNCE_MS);
  api.calls[0].answer({ ok: false, status: 500 });
  await flush();
  assert.equal(namer.name(A), undefined, "coordinates meanwhile");
  namer.want([A]);
  await timers.advance(NAME_DEBOUNCE_MS);
  assert.equal(api.calls.length, 1, "not asked again at once");
  await timers.advance(FAILED_RETRY_MS);
  assert.equal(api.calls.length, 2, "asked again once the wait is over, with no new change to the plan");
  api.calls[1].answer(found({ ...PLACE, name: "Lincoln Memorial" }));
  await flush();
  assert.equal(namer.name(A)?.name, "Lincoln Memorial");
});

test("a point no longer in the plan is not looked up", async () => {
  const { timers, api, namer } = namerRig();
  namer.want([A, B, C]);
  await timers.advance(NAME_DEBOUNCE_MS);
  namer.want([A]);
  api.calls[0].answer(found(PLACE));
  await timers.advance(NAME_DEBOUNCE_MS * 2);
  assert.deepEqual(api.calls.map((c) => c.arg), [A]);
});

test("a busy lookup is tried again once", async () => {
  const { timers, api, namer } = namerRig();
  namer.want([A]);
  await timers.advance(NAME_DEBOUNCE_MS);
  api.calls[0].answer({ ok: false, status: 429, retryAfterS: 1 });
  await flush();
  await timers.advance(RETRY_CAP_MS);
  assert.equal(api.calls.length, 2);
  api.calls[1].answer(found(PLACE));
  await flush();
  assert.equal(namer.name(A)?.name, "Union Station");
});

// --- what a pick does -----------------------------------------------------------

test("by default a pick is the start, then the destination, then a stop where it adds the least (v0.7.0)", () => {
  assert.deepEqual(applyPlace([], A, defaultChoice(0)), [A]);
  assert.deepEqual(applyPlace([A], B, defaultChoice(1)), [A, B]);
  // "Keep adding stops by search": with a start and an end, a pick is a stop on the leg it lengthens least.
  const between: LonLat = [(A[0] + B[0]) / 2, (A[1] + B[1]) / 2];
  assert.equal(defaultChoice(2), "via");
  assert.deepEqual(applyPlace([A, B], between, defaultChoice(2)), [A, between, B]);
  // "Make this the destination" is still a pick's other choice; a full route takes no stop, so a new destination.
  assert.deepEqual(applyPlace([A, B], C, "end"), [A, C]);
  // On a loop, the destination goes after the start and the stops; it never replaces a stop (App ends the loop).
  assert.deepEqual(applyPlace([A, B], C, "end", true), [A, B, C]);
  assert.equal(placeEffect(2, "end", true), "end");
  assert.equal(placeEffect(2, "via", true), "via");
  assert.equal(defaultChoice(MAX_POINTS, false, true), "end");
});

test("a pick can be made the start once there is one", () => {
  assert.deepEqual(applyPlace([A], B, "start"), [B]);
  assert.deepEqual(applyPlace([A, B], C, "start"), [C, B]);
  assert.deepEqual(applyPlace([A, C, B], B, "start"), [B, C, B]);
  assert.equal(placeEffect(2, "start"), "replace-start");
});

test("asked for, a pick is a via between the start and the end", () => {
  const via: LonLat = [-77.03, 38.893];
  assert.deepEqual(applyPlace([A, B], via, "via"), [A, via, B]);
  assert.equal(placeEffect(2, "via"), "via");
});

test("with fewer than two points, a via is the start or the end", () => {
  assert.deepEqual(applyPlace([], A, "via"), [A]);
  assert.deepEqual(applyPlace([A], B, "via"), [A, B]);
  assert.deepEqual([placeEffect(0, "via"), placeEffect(1, "via")], ["start", "end"]);
});

test("the choice the box starts on is always one on offer", () => {
  for (const count of [0, 1, 2, 5, MAX_POINTS]) {
    assert.ok(choicesFor(count, count >= MAX_POINTS).includes(defaultChoice(count, false, count >= MAX_POINTS)), `count ${count}`);
  }
});

test("the choices on offer follow the plan", () => {
  assert.deepEqual(choicesFor(0, false), ["start"]);
  assert.deepEqual(choicesFor(1, false), ["start", "end"]);
  assert.deepEqual(choicesFor(2, false), ["start", "end", "via"]);
  assert.deepEqual(choicesFor(MAX_POINTS, true), ["start", "end"], "a full route can still move its ends");
});

test("a via on a full route changes nothing", () => {
  const full: LonLat[] = Array.from({ length: MAX_POINTS }, (_, i) => [-77 + i / 100, 38.9]);
  assert.deepEqual(applyPlace(full, A, "via"), full);
  assert.equal(applyPlace(full, A, "end").length, MAX_POINTS);
});

test("each result has a short type from its OSM tag", () => {
  const type = (osm_key: string | null, osm_value: string | null, kind = "other") => placeType({ kind, osm_key, osm_value });
  assert.equal(type("railway", "station"), "Rail station");
  assert.equal(type("public_transport", "station"), "Station");
  assert.equal(type("shop", "bicycle"), "Bike shop");
  assert.equal(type("leisure", "park"), "Park");
  assert.equal(type("highway", "cycleway"), "Trail");
  assert.equal(type("highway", "residential"), "Street");
  assert.equal(type("place", "house"), "Address");
  assert.equal(type("place", "neighbourhood"), "Neighborhood");
  assert.equal(type("place", "town"), "Town");
  assert.equal(type("amenity", "bicycle_rental"), "Bike share");
  assert.equal(type("highway", "bus_stop"), "Bus stop");
  assert.equal(type(null, null, "trail"), "Trail");
  assert.equal(type("highway", null, "street"), "Street");
  assert.equal(type(null, null, "street"), "Street", "a point named for its street");
  assert.equal(type("amenity", "yes"), "Place", "a bare yes says nothing");
  assert.equal(type("tourism", "information_office"), "Information office");
  assert.equal(type(null, null), "Place");
  assert.equal(type("building", "yes"), "Building");
  assert.equal(type(null, "intersection"), "Intersection");
  assert.equal(type(null, "trail_mile"), "Trail mile");
  assert.equal(type(null, "trail_place", "trail"), "Trail");
  const types = new Set([
    type("railway", "station"),
    type("railway", "subway_entrance"),
    type("shop", "bicycle"),
    type("shop", "gift"),
    type("amenity", "restaurant"),
    type("aeroway", "aerodrome"),
  ]);
  assert.equal(types.size, 6, "different places, different types");
});

test("a result keeps its OSM identity and tag, and a malformed one is dropped", async () => {
  const { impl } = respond(200, {
    results: [
      { ...PLACE, osm_type: "N", osm_id: 738189330, osm_key: "railway", osm_value: "station" },
      { ...PLACE, name: "Odd", osm_type: "X", osm_id: 1.5, osm_key: 7, osm_value: null },
    ],
    attribution: [],
  });
  const result = await fetchPlaces("/api/geocode?q=union", impl);
  assert.ok(result.ok);
  const [station, odd] = result.places;
  assert.deepEqual([station.osm_type, station.osm_id, station.osm_key, station.osm_value], ["N", 738189330, "railway", "station"]);
  assert.deepEqual([odd.osm_type, odd.osm_id, odd.osm_key, odd.osm_value], [null, null, null, null]);
});

test("coordinates read latitude first", () => {
  assert.match(coordinatesText([-77.05, 38.89]), /38\.89.*-77\.05/);
});

test("the link carries points and ride type only, never a name", () => {
  const hash = encodePlan([A, B], "default");
  assert.deepEqual([...new URLSearchParams(hash.slice(1)).keys()].sort(), ["preset", "q"]);
  assert.equal(decodePlan(hash).points.length, 2);
});

test("a list is shown only for the query in the box, never one typed past", () => {
  const answer = found(PLACE);
  assert.deepEqual(displayedPlaces("Union  Station ", normalQuery("Union Station"), answer), [PLACE]);
  assert.deepEqual(displayedPlaces("Purcellville", "Baltimore Penn Station", answer), []);
  assert.deepEqual(displayedPlaces("Union Station", "Union Station", { ok: false, status: 502 }), []);
  assert.deepEqual(displayedPlaces("Union Station", "Union Station", null), []);
});

test("a search the geocoder did not answer in time is tried once more", async () => {
  const { timers, api, runner, results } = searchRig();
  runner.request("Lincoln Memorial");
  await timers.advance(SEARCH_DEBOUNCE_MS);
  api.calls[0].answer({ ok: false, status: 502 });
  await flush();
  await timers.advance(RETRY_CAP_MS);
  assert.equal(api.calls.length, 2);
  api.calls[1].answer(found(PLACE));
  await flush();
  assert.equal(results.length, 1);
  assert.equal(results[0][1].ok, true);
});

// --- the search box's own logic (PlaceSearch.tsx renders from these) ---------

test("the constants riders feel are the ones written down", () => {
  assert.equal(SEARCH_DEBOUNCE_MS, 250);
  assert.equal(NAME_DEBOUNCE_MS, 400);
  assert.equal(RETRY_CAP_MS, 1500);
  assert.equal(MIN_QUERY_CHARS, 3);
  assert.equal(MAX_QUERY_CHARS, 200);
  assert.equal(FAILED_RETRY_MS, 30_000);
});

test("the arrows move through the list and wrap; with no list they do nothing", () => {
  const at = (active: number, key: string, count = 3) =>
    comboboxKey(key, { active, count, expanded: true, hasQuery: true });
  assert.deepEqual(at(-1, "ArrowDown"), { kind: "move", active: 0 });
  assert.deepEqual(at(0, "ArrowDown"), { kind: "move", active: 1 });
  assert.deepEqual(at(2, "ArrowDown"), { kind: "move", active: 0 }, "wraps from the last to the first");
  assert.deepEqual(at(0, "ArrowUp"), { kind: "move", active: 2 }, "wraps from the first to the last");
  assert.deepEqual(at(-1, "ArrowUp"), { kind: "move", active: 2 });
  assert.deepEqual(at(-1, "ArrowDown", 0), { kind: "none" });
});

test("Enter picks the highlighted place, else the first, and nothing from a closed list", () => {
  const enter = (active: number, expanded = true) =>
    comboboxKey("Enter", { active, count: 3, expanded, hasQuery: true });
  assert.deepEqual(enter(1), { kind: "pick", index: 1 });
  assert.deepEqual(enter(-1), { kind: "pick", index: 0 });
  assert.deepEqual(enter(1, false), { kind: "none" }, "a list not showing picks nothing");
  assert.deepEqual(comboboxKey("Enter", { active: -1, count: 0, expanded: true, hasQuery: true }), { kind: "none" });
});

test("Escape closes an open list, then clears the box, then does nothing", () => {
  assert.deepEqual(comboboxKey("Escape", { active: 0, count: 2, expanded: true, hasQuery: true }), { kind: "close" });
  assert.deepEqual(comboboxKey("Escape", { active: -1, count: 2, expanded: false, hasQuery: true }), { kind: "clear" });
  assert.deepEqual(comboboxKey("Escape", { active: -1, count: 0, expanded: false, hasQuery: false }), { kind: "none" });
  assert.deepEqual(comboboxKey("x", { active: -1, count: 2, expanded: true, hasQuery: true }), { kind: "none" });
});

test("the list shown is for the query in the box, never one typed past (the round-0 bug)", () => {
  const answer = found(PLACE);
  assert.deepEqual(displayedPlaces("Purcellville", "Baltimore Penn Station", answer), []);
  assert.deepEqual(displayedPlaces("Baltimore Penn Station", "Baltimore Penn Station", answer), [PLACE]);
});

test("a choice no longer on offer gives way to the plan's default", () => {
  assert.equal(choiceInForce("via", 3, false), "via");
  assert.equal(choiceInForce("via", 1, false), "end", "a stop needs a start and an end");
  assert.equal(choiceInForce("via", MAX_POINTS, true), "end", "a full route takes no stop");
  assert.equal(choiceInForce("start", 2, false), "start");
  assert.equal(choiceInForce(null, 0, false), "start");
  assert.equal(choiceInForce(null, 2, false), "via", "with a start and an end, a stop (v0.7.0)");
  assert.equal(choiceInForce(null, 1, false), "end");
});

test("the search box's request goes ahead of names waiting at the gate", async () => {
  const gate = new GeoGate();
  const order: string[] = [];
  let release: () => void = () => {};
  const answered: GeoResult = found();
  const fetchImpl = (url: string) => {
    order.push(url.split("?")[0]);
    if (order.length > 1) return Promise.resolve(answered);
    return new Promise<GeoResult>((resolve) => {
      release = () => resolve(answered);
    });
  };
  const name = nameSender(gate, fetchImpl);
  const search = searchSender(gate, () => [-77.03, 38.9], fetchImpl);
  const first = name(A);
  const queued = name(B);
  const typed = search("Union Station");
  await flush();
  release();
  await Promise.all([first, queued, typed]);
  assert.deepEqual(order, ["/api/reverse", "/api/geocode", "/api/reverse"]);
});

test("a search is sent with the map's bias; a name with its point", async () => {
  const urls: string[] = [];
  const fetchImpl = async (url: string) => {
    urls.push(url);
    return found();
  };
  await searchSender(new GeoGate(), () => [-77.03, 38.9], fetchImpl)("Union Station");
  await nameSender(new GeoGate(), fetchImpl)(A);
  const search = new URL(urls[0], "http://site.test");
  assert.equal(search.searchParams.get("q"), "Union Station");
  assert.equal(Number(search.searchParams.get("lon")), -77.03);
  const name = new URL(urls[1], "http://site.test");
  assert.equal(name.pathname, "/api/reverse");
  assert.deepEqual([Number(name.searchParams.get("lon")), Number(name.searchParams.get("lat"))], A);
});

test("a search is biased toward the rider's known location while it is in view, else the map's centre", () => {
  const rider: LonLat = [-76.62, 39.29]; // Baltimore
  const centre: LonLat = [-77.03, 38.9]; // the map on DC
  const outside: LonLat = [COVERAGE_BBOX[2] + 0.5, 39.0];
  const baltimore: ViewBounds = [-76.75, 39.2, -76.5, 39.4];
  const dc: ViewBounds = [-77.15, 38.8, -76.9, 39.0];
  const region: ViewBounds = [-78.0, 38.2, -76.0, 39.8];
  assert.deepEqual(searchBiasPoint(rider, [-76.6, 39.3], baltimore), rider, "in view: the rider wins over the centre");
  assert.deepEqual(searchBiasPoint(rider, centre, dc), centre, "panned away to plan elsewhere: the map's centre");
  assert.deepEqual(searchBiasPoint(rider, centre, undefined), centre, "no view known: the map's centre");
  assert.deepEqual(searchBiasPoint(null, centre, dc), centre, "no location yet: the map's centre, as before");
  assert.deepEqual(searchBiasPoint(undefined, centre, dc), centre);
  assert.deepEqual(searchBiasPoint(outside, centre, [-78, 38, -75, 40]), centre, "a location outside the map's area is no bias");
  assert.equal(searchBiasPoint(outside, outside, [-78, 38, -75, 40]), undefined, "neither inside: no bias at all");
  assert.equal(searchBiasPoint(null, undefined, undefined), undefined);
  assert.deepEqual(searchBiasPoint([-76.61234, 39.28766], centre, region), [-76.61, 39.29], "rounded to about 1 km");
  const sent = new URL(searchUrl("coffee", searchBiasPoint([-76.61234, 39.28766], centre, region)), "http://site.test");
  assert.deepEqual([sent.searchParams.get("lon"), sent.searchParams.get("lat")], ["-76.61000", "39.29000"]);
});

test("a picked place keeps the name it was found by; one outside the map is refused", () => {
  const remembered: Array<[LonLat, string, string]> = [];
  const remember = (p: LonLat, name: string, label: string) => {
    remembered.push([p, name, label]);
  };
  assert.deepEqual(placeFromSearch(PLACE, remember), [PLACE.lon, PLACE.lat]);
  assert.deepEqual(remembered, [[[PLACE.lon, PLACE.lat], PLACE.name, PLACE.label]]);
  const outside = { ...PLACE, lon: COVERAGE_BBOX[2] + 0.5 };
  // Refused only once the site has said which areas it serves (a first visit beyond the home area, v0.48.2).
  assert.deepEqual(placeFromSearch(outside, () => {}), [outside.lon, outside.lat]);
  setCoverageAreas([COVERAGE_BBOX]);
  assert.equal(placeFromSearch(outside, remember), null);
  assert.equal(remembered.length, 1, "nothing remembered for a place refused");
});

// --- the mutation review's probes (round 1), kept -----------------------------

test("points about 50 m apart are named apart: the cache is ~10 m, not ~1 km", () => {
  assert.notEqual(placeKey(A), placeKey([A[0] + 0.0006, A[1]]));
});

test("a query of exactly the minimum length is sent", async () => {
  const { timers, api, runner } = searchRig();
  runner.request("Uni");
  await timers.advance(SEARCH_DEBOUNCE_MS);
  assert.equal(api.calls.length, 1);
});

test("a search with no answer at all (status 0) is tried once more", async () => {
  const { timers, api, runner } = searchRig();
  runner.request("Lincoln");
  await timers.advance(SEARCH_DEBOUNCE_MS);
  api.calls[0].answer({ ok: false, status: 0 });
  await flush();
  await timers.advance(RETRY_CAP_MS);
  assert.equal(api.calls.length, 2);
});

test("a retry waits out a Retry-After shorter than the cap", async () => {
  const { timers, api, runner } = searchRig();
  runner.request("Lincoln");
  await timers.advance(SEARCH_DEBOUNCE_MS);
  api.calls[0].answer({ ok: false, status: 429, retryAfterS: 1 });
  await flush();
  await timers.advance(999);
  assert.equal(api.calls.length, 1, "not before the second it was asked to wait");
  await timers.advance(1);
  assert.equal(api.calls.length, 2);
});

test("a new query gets a retry of its own", async () => {
  const { timers, api, runner } = searchRig();
  runner.request("Lincoln");
  await timers.advance(SEARCH_DEBOUNCE_MS);
  api.calls[0].answer({ ok: false, status: 503 });
  await flush();
  await timers.advance(RETRY_CAP_MS);
  api.calls[1].answer({ ok: false, status: 503 });
  await flush();
  runner.request("Purcellville");
  await timers.advance(SEARCH_DEBOUNCE_MS);
  api.calls[2].answer({ ok: false, status: 503 });
  await flush();
  await timers.advance(RETRY_CAP_MS);
  assert.equal(api.calls.length, 4);
});

test("a name busy twice is not asked a third time straight away", async () => {
  const { timers, api, namer } = namerRig();
  namer.want([A]);
  await timers.advance(NAME_DEBOUNCE_MS);
  api.calls[0].answer({ ok: false, status: 429 });
  await flush();
  await timers.advance(RETRY_CAP_MS);
  api.calls[1].answer({ ok: false, status: 429 });
  await flush();
  await timers.advance(RETRY_CAP_MS * 4);
  assert.equal(api.calls.length, 2);
});

test("a search's name, remembered while that point's lookup is in flight, is kept", async () => {
  const { timers, api, namer } = namerRig();
  namer.want([A]);
  await timers.advance(NAME_DEBOUNCE_MS);
  namer.remember(A, "Lincoln Memorial");
  api.calls[0].answer(found({ ...PLACE, name: "Henry Bacon Drive Northwest" }));
  await flush();
  assert.equal(namer.name(A)?.name, "Lincoln Memorial");
});

test("the box shows no list, and Enter has nothing to pick, for a query typed past", () => {
  const view = searchView({
    query: "Purcellville",
    answered: "Baltimore Penn Station",
    result: found(PLACE),
    open: true,
    pointCount: 2,
    full: false,
    chosen: null,
  });
  assert.deepEqual(view.places, []);
  assert.equal(view.expanded, false);
  assert.equal(view.searching, true, "the query in the box is still being looked up");
  const enter = comboboxKey("Enter", { active: 0, count: view.places.length, expanded: view.expanded, hasQuery: true });
  assert.deepEqual(enter, { kind: "none" });
});

test("the box's view of an answered query: its places, its choice and what a pick does", () => {
  const view = searchView({
    query: " Union  Station",
    answered: "Union Station",
    result: found(PLACE),
    open: true,
    pointCount: 1,
    full: false,
    chosen: "via",
  });
  assert.deepEqual(view.places, [PLACE]);
  assert.equal(view.expanded, true);
  assert.equal(view.answeredNow, true);
  assert.equal(view.searching, false);
  assert.deepEqual(view.choices, ["start", "end"]);
  assert.equal(view.choice, "end", "a stale stop gives way");
  assert.equal(view.effect, "end");
  const closed = searchView({ query: "Union Station", answered: "Union Station", result: found(PLACE), open: false, pointCount: 0, full: false, chosen: null });
  assert.equal(closed.expanded, false);
  const short = searchView({ query: "Un", answered: "", result: null, open: true, pointCount: 0, full: false, chosen: null });
  assert.equal(short.searching, false, "too short to be looked up");
});

test("a point put back after its lookup failed out of the plan is asked again (undo)", async () => {
  // The round-3 review's probe: Ctrl+Z (wip/tiles) makes this easy to reach.
  const { timers, api, namer } = namerRig();
  namer.want([A, B]);
  await timers.advance(NAME_DEBOUNCE_MS);
  namer.want([B]); // A removed while its request is in flight
  api.calls[0].answer({ ok: false, status: 500 }); // A fails, out of the plan
  await flush();
  await timers.advance(NAME_DEBOUNCE_MS);
  api.calls[1].answer(found({ ...PLACE, name: "Bee" }));
  await flush();
  namer.want([A, B]); // undo: A is back, failed and not yet due
  await timers.advance(FAILED_RETRY_MS * 4);
  assert.equal(api.calls.length, 3, "A is asked again");
  assert.deepEqual(api.calls[2].arg, A);
});

test("re-arming replaces the retry timer rather than adding one", async () => {
  const { timers, api, namer } = namerRig();
  namer.want([A, B]);
  await timers.advance(NAME_DEBOUNCE_MS);
  api.calls[0].answer({ ok: false, status: 500 });
  await flush();
  await timers.advance(5_000);
  api.calls[1].answer({ ok: false, status: 500 });
  await flush();
  assert.equal(timers.count(), 1, "one retry timer for the two failures");
  namer.want([A, B]);
  namer.want([A, B]);
  await timers.advance(NAME_DEBOUNCE_MS);
  assert.equal(timers.count(), 1, "and still one after the plan is re-sent");
});

test("a picked station goes to its bike entrance and keeps the station's name", () => {
  const remembered: Array<[LonLat, string, string]> = [];
  const remember = (p: LonLat, name: string, label: string) => {
    remembered.push([p, name, label]);
  };
  const entrancePoint: LonLat = [PLACE.lon + 0.001, PLACE.lat];
  const entrance = (found: Place) => (found.osm_value === "station" ? entrancePoint : null);
  const station = { ...PLACE, osm_key: "railway", osm_value: "station" };
  assert.deepEqual(placeFromSearch(station, remember, entrance), entrancePoint);
  assert.deepEqual(remembered, [[entrancePoint, station.name, station.label]]);
  // Any other place stays where it was found.
  assert.deepEqual(placeFromSearch(PLACE, remember, entrance), [PLACE.lon, PLACE.lat]);
  // An entrance outside the map is not used; the station's own point is.
  const outside: LonLat = [COVERAGE_BBOX[2] + 0.5, PLACE.lat];
  assert.deepEqual(placeFromSearch(station, remember, () => outside), [PLACE.lon, PLACE.lat]);
});

// --- nearest the start first, with the distance (P2) ------------------------------

const SCOTT_CIRCLE: LonLat = [-77.0365, 38.9077];
const at = (name: string, area: string, lon: number, lat: number, extra: Partial<Place> = {}): Place => ({
  name,
  label: `${name}, ${area}`,
  lon,
  lat,
  kind: "house",
  osm_key: "shop",
  osm_value: "supermarket",
  ...extra,
});

test("places found are listed nearest the start first; with no start, in the server's order", () => {
  const petworth = at("Safeway", "Ward 4, Petworth", -77.0254, 38.9406);
  const dupont = at("Safeway", "Dupont Circle, Washington", -77.0416, 38.9105);
  const southwest = at("Safeway", "Ward 6, Southwest Waterfront", -77.0175, 38.8787);
  const server = [petworth, southwest, dupont];
  assert.deepEqual(nearestFirst(server, SCOTT_CIRCLE, "Safeway"), [dupont, southwest, petworth]);
  assert.deepEqual(nearestFirst(server, undefined, "Safeway"), server);
  assert.deepEqual(nearestFirst(server, null, "Safeway"), server);
  // A new list: the server's is not reordered in place.
  assert.deepEqual(server, [petworth, southwest, dupont]);
});

test("a city the server puts first for its own name stays ahead of a nearer beach that shares a word", () => {
  // 2026-12-26: "Virginia Beach" from DC. The server moves the city ahead of Lake Barcroft Beach, which Photon
  // matched by "Beach" in its name and "Virginia" in its address; the list keeps it first, 140 miles away.
  const city = at("Virginia Beach", "Virginia", -75.978, 36.8529, { kind: "city", osm_key: "place", osm_value: "city" });
  const lake = at("Lake Barcroft Beach", "Fairfax County, Virginia", -77.1557, 38.8496, { osm_key: "leisure", osm_value: "beach_resort" });
  assert.deepEqual(nearestFirst([city, lake], SCOTT_CIRCLE, "Virginia Beach"), [city, lake]);
});

test("the places that answer the words by name come first, then the rest, each nearest first", () => {
  // "Safeway" typed: a fuzzy match near the start does not jump ahead of the Safeways.
  const safeKleen = at("Safety-Kleen", "Ward 2, Washington", -77.037, 38.908, { osm_value: "car_repair" });
  const far = at("Safeway", "Ward 4, Petworth", -77.0254, 38.9406);
  const near = at("Safeway", "Dupont Circle, Washington", -77.0416, 38.9105);
  assert.deepEqual(nearestFirst([safeKleen, far, near], SCOTT_CIRCLE, "safeway"), [near, far, safeKleen]);
  // "grocery", which the server answers with supermarkets by tag: none is named for it, so all go by distance.
  const giant = at("Giant", "Ward 1, Columbia Heights", -77.032, 38.928);
  assert.deepEqual(nearestFirst([giant, near], SCOTT_CIRCLE, "grocery"), [near, giant]);
  // The same, named: Grocery Outlets by distance (the test rider's first result was one 66 minutes away).
  const fallsChurch = at("Grocery Outlet", "Winter Hill, Falls Church", -77.17, 38.88);
  const silverSpring = at("Grocery Outlet", "Rock Creek Shopping Center, Silver Spring", -77.05, 38.99);
  const westminster = at("Grocery Outlet", "Carroll Meadows, Westminster", -77.0, 39.57);
  assert.deepEqual(nearestFirst([fallsChurch, westminster, silverSpring], SCOTT_CIRCLE, "grocery"), [silverSpring, fallsChurch, westminster]);
});

test("a boundary stone asked for by its name stays ahead of the nearer pub called Boundary Stone", () => {
  const row = (name: string, at: [number, number], osm_value: string, osm_id: number | null): Place => ({ name, label: name, lon: at[0], lat: at[1], kind: "house", osm_key: "historic", osm_value, osm_id });
  const se8 = row("Boundary stone, SE 8", [-77.01425, 38.81092], "boundary_stone", null);
  const pub = row("Boundary Stone", [-77.012737, 38.915273], "pub", 1785566200);
  assert.deepEqual(nearestFirst([se8, pub], SCOTT_CIRCLE, "SE8 boundary stone"), [se8, pub]);
  assert.deepEqual(nearestFirst([pub, se8], SCOTT_CIRCLE, "boundary stone"), [pub, se8]);
});

test("a crossing or a trail's mile, asked for by its name, stays ahead of nearer rows", () => {
  const own = (name: string, osm_value: string): Place => ({ name, label: name, lon: -77.03195, lat: 38.91696, kind: "other", osm_key: null, osm_value, osm_id: null });
  const near = at("14th & U Street Market", "Ward 2, Washington", -77.0365, 38.9073);
  const corners = [own("14th Street Northwest & U Street Northwest", "intersection"), own("14th Street Southeast & U Street Southeast", "intersection"), near];
  // No digit first, which would keep the server's order as an address does.
  assert.deepEqual(nearestFirst(corners, SCOTT_CIRCLE, "U and 14th"), corners);
  for (const [name, value] of [["Capital Crescent Trail mile 3", "trail_mile"], ["Capital Crescent Trail at Bethesda", "trail_place"]]) {
    const rows = [own(name, value), near];
    assert.deepEqual(nearestFirst(rows, SCOTT_CIRCLE, name), rows);
  }
});

// The report of 2026-12-29: the box moved the server's best answer down.
test("the server's first place stays first, but the nearest branch of a business leads", () => {
  const NOMA: LonLat = [-77.0, 38.91];
  const airport = at("Ronald Reagan Washington National Airport", "Arlington", -77.0403, 38.8528, { osm_key: "aeroway", osm_value: "aerodrome" });
  const hotel = at("Embassy Suites Crystal City National Airport", "Arlington", -77.0515, 38.8556, { osm_key: "tourism", osm_value: "hotel" });
  const lot = at("National Airport Parking", "Arlington", -77.045, 38.87, { osm_key: "amenity", osm_value: "parking" });
  assert.deepEqual(nearestFirst([airport, hotel, lot], NOMA, "National Airport"), [airport, lot, hotel]);
  const far = at("CVS", "Bethesda", -77.094, 38.984, { osm_key: "amenity", osm_value: "pharmacy" });
  const branch = at("CVS Pharmacy", "NoMa", -77.004, 38.906, { osm_key: "amenity", osm_value: "pharmacy" });
  assert.deepEqual(nearestFirst([far, branch], NOMA, "CVS"), [branch, far]);
});

// The server's rows on the trial index, 2026-12-29: a street stood first and stayed there.
test("a street nobody asked for is behind the place with the name typed", () => {
  const street = (name: string, lon: number, lat: number) => at(name, "", lon, lat, { kind: "street", osm_key: "highway", osm_value: "tertiary" });
  const first = (rows: Place[], from: LonLat, query: string) => nearestFirst(rows, from, query)[0].name;
  const NOMA: LonLat = [-77.0, 38.91];
  const VIENNA: LonLat = [-77.265, 38.901];
  const COLUMBIA: LonLat = [-76.861, 39.2037];
  const park = at("Tenley Circle", "", -77.078943, 38.946187, { osm_key: "leisure", osm_value: "park" });
  const circle = street("Tenley Circle Northwest", -77.079004, 38.945997);
  assert.equal(first([circle, park], NOMA, "Tenley Circle"), "Tenley Circle");
  assert.equal(first([circle, park], NOMA, "Tenley Circle NW"), "Tenley Circle Northwest");
  // A bus stop named for the corner, nearer Vienna, comes before the landing in the server's order.
  const landing = [
    street("Ferry Landing Road", -77.109244, 38.704175),
    at("Mt Vernon Hwy at Ferry Landing Rd", "", -77.117694, 38.707568, { osm_key: "highway", osm_value: "bus_stop" }),
    at("Mt Vernon Ferry Landing", "", -77.088243, 38.705018, { osm_key: "amenity", osm_value: "ferry_terminal" }),
  ];
  for (const from of [NOMA, VIENNA]) assert.equal(first(landing, from, "Mt Vernon Ferry Landing"), "Mt Vernon Ferry Landing");
  const parkway = street("Air and Space Museum Parkway", -77.42263, 38.919814);
  const museum = at("National Air and Space Museum", "", -77.019815, 38.888135, { osm_key: "tourism", osm_value: "museum" });
  // From Vienna the Parkway is the nearer.
  for (const from of [COLUMBIA, VIENNA]) {
    assert.equal(first([parkway, museum], from, "Air and Space Museum"), "National Air and Space Museum");
    assert.equal(first([parkway, museum], from, "Air and Space Museum Pkwy"), "Air and Space Museum Parkway");
  }
  // With no place of the name, the server's street stays.
  assert.equal(first([parkway, park], VIENNA, "Air and Space"), "Air and Space Museum Parkway");
});

// The site's own answers for public places, in its order (GET /api/geocode, searched from downtown Washington,
// 2026-12-24): [name, OSM key, value, lon, lat].
const ANSWERS: Record<string, [string, string, string, number, number][]> = {
  "Union Station": [
    ["Union Station", "railway", "station", -77.007414, 38.897766],
    ["Union Station Plaza", "leisure", "park", -77.006481, 38.896517],
    ["Union Station Drive Northeast", "highway", "tertiary", -77.007625, 38.897189],
    ["Union Station Bus Deck Access", "highway", "footway", -77.006322, 38.899068],
  ],
  "Lincoln Memorial": [
    ["Lincoln Memorial", "leisure", "park", -77.050211, 38.889265],
    ["Lincoln Memorial", "building", "yes", -77.050172, 38.889214],
    ["Lincoln Memorial Circle Northwest", "highway", "tertiary", -77.049398, 38.89027],
    ["Lincoln Memorial Circle Southwest", "highway", "pedestrian", -77.049045, 38.888875],
  ],
  "Union Market": [
    ["Union Market", "amenity", "marketplace", -76.997405, 38.90861],
    ["Union Market", "place", "neighbourhood", -76.998458, 38.908782],
    ["Union Market ACE Hardware", "shop", "hardware", -77.002257, 38.906583],
    ["i5 Union Market", "building", "apartments", -77.001514, 38.907901],
    ["The Lanes at Union Market", "building", "apartments", -76.999589, 38.907003],
    ["Ledger Union Market", "building", "apartments", -76.999298, 38.909477],
  ],
  "Union Station Drive": [
    ["Union Station Drive Northeast", "highway", "tertiary", -77.007625, 38.897189],
    ["Union Station", "railway", "station", -77.007414, 38.897766],
    ["Washington Union Station", "tourism", "attraction", -77.006146, 38.897643],
  ],
  "Takoma Metro": [
    ["Takoma", "railway", "station", -77.017897, 38.97563],
    ["Takoma Metro", "amenity", "bicycle_rental", -77.016835, 38.975249],
    ["Metro Village Apartments", "building", "apartments", -77.018668, 38.976264],
  ],
  "Bethesda": [
    ["Bethesda", "place", "city", -77.094245, 38.984682],
    ["Bethesda", "boundary", "statistical", -77.123359, 38.981273],
    ["Bethesda", "railway", "station", -77.094167, 38.984377],
    ["Bethesda-Chevy Chase High School", "amenity", "school", -77.089697, 38.986863],
    ["Bethesda Bagels", "amenity", "fast_food", -77.004808, 38.876745],
    ["Bethesda Baptist Church", "amenity", "place_of_worship", -76.986245, 38.911209],
  ],
  "Lincoln Mem": [
    ["Lincoln Memorial", "leisure", "park", -77.050211, 38.889265],
    ["Lincoln Memorial", "building", "yes", -77.050172, 38.889214],
    ["Lincoln Memorial Circle Northwest", "highway", "primary", -77.050698, 38.890154],
    ["Lincoln Memorial Circle Southwest", "highway", "pedestrian", -77.049045, 38.888875],
  ],
  "Harpers Ferry": [
    ["Harpers Ferry", "place", "village", -77.731977, 39.323418],
    ["Harpers Ferry National Historical Park", "boundary", "protected_area", -77.768805, 39.325942],
    ["Harpers Ferry", "railway", "station", -77.731012, 39.324516],
    ["Harpers Ferry", "railway", "signal_box", -77.725774, 39.324166],
    ["Harpers Ferry Children's Park", "leisure", "park", -77.741998, 39.325692],
    ["Harpers Ferry Road", "highway", "secondary", -77.731255, 39.239545],
  ],
  "Lincoln": [
    ["Lincoln Memorial", "leisure", "park", -77.050211, 38.889265],
    ["Lincoln Memorial", "building", "yes", -77.050172, 38.889214],
    ["Lincoln Park", "tourism", "park", -76.989917, 38.889794],
    ["Lincoln", "shop", "car", -77.093052, 38.982484],
    ["Lincoln Theatre", "amenity", "theatre", -77.028986, 38.917397],
    ["Lincoln Temple United Church of Christ", "amenity", "place_of_worship", -77.026674, 38.912817],
  ],
  "Great Falls": [
    ["Great Falls", "place", "town", -77.288316, 38.998165],
    ["Great Falls Street", "highway", "secondary", -77.172478, 38.888629],
    ["Great Falls Street", "highway", "secondary", -77.180129, 38.902513],
  ],
};
const DUPONT: LonLat = [-77.0434, 38.9096];
const answer = (q: string): Place[] => ANSWERS[q].map(([name, osm_key, osm_value, lon, lat]) => ({ name, label: name, kind: "other", osm_key, osm_value, lon, lat }));
const top = (q: string, typed = q, n = 1) => nearestFirst(answer(q), DUPONT, typed).slice(0, n).map((p) => `${p.name} (${p.osm_value})`);

test("the place named what was typed is ahead of nearer streets and shops named with it (the trial rides, 2026-12-24)", () => {
  assert.deepEqual(top("Union Station"), ["Union Station (station)"]);
  assert.deepEqual(top("Lincoln Memorial"), ["Lincoln Memorial (park)"]);
  assert.deepEqual(top("Union Market", "union market", 3), ["Union Market (marketplace)", "Union Market (neighbourhood)", "Union Market ACE Hardware (hardware)"]);
  // Typed with its state, with "the", or not yet finished.
  assert.deepEqual(top("Union Station", "Union Station, Washington, DC"), ["Union Station (station)"]);
  assert.deepEqual(top("Union Station", "Union Station DC"), ["Union Station (station)"]);
  assert.deepEqual(top("Lincoln Memorial", "the Lincoln Memorial"), ["Lincoln Memorial (park)"]);
  assert.deepEqual(top("Lincoln Mem"), ["Lincoln Memorial (park)"]);
  // Of one name, the server's order of kinds: the town, not the signal box across the river nearer the start.
  assert.deepEqual(top("Bethesda"), ["Bethesda (city)"]);
  assert.deepEqual(top("Harpers Ferry", undefined, 3), ["Harpers Ferry (village)", "Harpers Ferry (station)", "Harpers Ferry (signal_box)"]);
  assert.deepEqual(top("Great Falls"), ["Great Falls (town)"]);
});

test("the street or station the words ask for comes first", () => {
  for (const typed of ["Union Station Drive", "union station dr", "Union Station Dr NE"]) {
    assert.deepEqual(top("Union Station Drive", typed), ["Union Station Drive Northeast (tertiary)"], typed);
  }
  // The station Takoma, not the bike share dock named "Takoma Metro".
  assert.deepEqual(top("Takoma Metro"), ["Takoma (station)"]);
  const street = { name: "Wisconsin Avenue Northwest", kind: "street", osm_key: "highway", osm_value: "secondary" };
  assert.equal(nameFit(street, "Wisconsin Ave"), "asked");
  assert.equal(nameFit(street, "Wisconsin Ave NW"), "asked");
  assert.equal(nameFit(street, "Wisconsin Ave SE"), null);
  assert.equal(nameFit({ ...street, name: "Dupont Circle Northwest" }, "Dupont Circle"), null, "a circle is as often the neighborhood");
  assert.equal(nameFit({ ...street, name: "Mount Vernon Trail", osm_value: "cycleway" }, "Mt Vernon Trail"), "asked");
  // A station by a train's words, whose own name has none of them.
  const station = { name: "Exton", kind: "house", osm_key: "railway", osm_value: "station" };
  for (const typed of ["Exton train station", "Exton Amtrak", "Exton light rail", "Exton, PA station", "Exton station, Chester, PA"]) assert.equal(nameFit(station, typed), "asked", typed);
  assert.equal(nameFit({ ...station, name: "Trenton Transit Center" }, "Trenton train station"), "equal");
  assert.equal(nameFit({ ...station, name: "Trenton Transit Center" }, "Trenton, NJ train station"), "equal");
  assert.equal(nameFit({ ...station, osm_key: "place", osm_value: "town" }, "Exton train station"), null);
});

test("a longer name the server puts first is not passed by a shop across town named just the word", () => {
  // "Lincoln": a car dealer in Bethesda is named just that.
  const names = nearestFirst(answer("Lincoln"), DUPONT, "Lincoln").map((p) => `${p.name} (${p.osm_value})`);
  assert.ok(names.indexOf("Lincoln Memorial (park)") < names.indexOf("Lincoln (car)"), names.join(", "));
  assert.equal(nameFit({ name: "Trader Joe's", kind: "house", osm_key: "shop", osm_value: "supermarket" }, "trader joes"), "equal");
});

test("the nearest branch of a business comes first, though one far away is named just what was typed (the review, 2026-12-24)", () => {
  // Real chains, the far branch named exactly: [name typed, OSM key, value, the near branch's name].
  const chains = [
    ["CVS", "amenity", "pharmacy", "CVS Pharmacy"],
    ["Giant", "shop", "supermarket", "Giant Food"],
    ["Walmart", "shop", "supermarket", "Walmart Supercenter"],
    ["Hampton Inn", "tourism", "hotel", "Hampton Inn Washington"],
    ["Bank of America", "amenity", "atm", "Bank of America ATM"],
  ];
  for (const [typed, osm_key, osm_value, name] of chains) {
    const far = at(typed, "Bowie", -76.78, 38.99, { osm_key, osm_value });
    const near = at(name, "Dupont Circle, Washington", -77.0425, 38.9105, { osm_key, osm_value });
    const other = at("Corner Store", "Dupont Circle, Washington", -77.0434, 38.9097);
    assert.deepEqual(nearestFirst([far, other, near], DUPONT, typed), [near, far, other], typed);
    assert.deepEqual(nearestFirst([near, far, other], DUPONT, typed.slice(0, 3)).slice(0, 2), [near, far], "not yet finished");
  }
  // From next door to the hardware store named for it, Union Market is still first: a market is a place, not a branch.
  const market = nearestFirst(answer("Union Market"), [-77.0022, 38.9066], "Union Market").map((p) => p.osm_value);
  assert.deepEqual(market.slice(0, 2), ["marketplace", "neighbourhood"]);
  assert.ok(market.includes("hardware"));
  // A town is not passed by the nearer shop with its name.
  const town = at("Bethesda", "Maryland", -77.094, 38.985, { osm_key: "place", osm_value: "city" });
  const shop = at("Bethesda", "Washington", -77.043, 38.91);
  assert.deepEqual(nearestFirst([town, shop], DUPONT, "Bethesda"), [town, shop]);
});

test("an address keeps the server's order, which weighs the number and the street", () => {
  const whiteHouse = at("White House", "Ward 2, Washington", -77.0365, 38.8977, { osm_key: "office", osm_value: "government" });
  const apartments = at("1600 Pennsylvania Ave SE Apartments", "Ward 6, Barney Circle", -76.98, 38.88, { osm_key: "building", osm_value: "apartments" });
  assert.deepEqual(nearestFirst([whiteHouse, apartments], [-76.98, 38.881], "1600 pennsylvania"), [whiteHouse, apartments]);
});

test("a name answers the words when each word of three letters or more begins one of its words", () => {
  const place = { name: "Café Saint-Ex", label: "Café Saint-Ex, Logan Circle, Washington" };
  assert.ok(namesQuery(place, "cafe saint"));
  assert.ok(namesQuery(place, "SAINT EX"), "a two-letter word is left out");
  assert.ok(namesQuery(place, "logan"), "the label counts");
  assert.ok(namesQuery(place, "1400 14th st nw cafe") === false, "14th is a word of its own");
  assert.ok(namesQuery(place, "1400 st nw cafe"), "numbers and short words are left out");
  assert.ok(!namesQuery(place, "saint pizza"));
  assert.ok(!namesQuery({ name: "Safeway", label: "Safeway, Dupont Circle, Washington" }, "grocery"));
});

test("a result's row says the area and the distance from the start, miles first", () => {
  const dupont = at("Safeway", "Dupont Circle, Washington", -77.0416, 38.9105);
  assert.equal(placeDistance(dupont, SCOTT_CIRCLE), "0.3 mi (0.5 km)");
  assert.equal(placeRowLine(dupont, SCOTT_CIRCLE), "Dupont Circle, Washington · 0.3 mi (0.5 km)");
  // With no start, the area alone; the name is on the line above, so it is not said twice.
  assert.equal(placeRowLine(dupont, undefined), "Dupont Circle, Washington");
  // A label that does not begin with the name stays whole; one that is the name leaves the distance alone.
  assert.equal(placeRowLine({ ...dupont, label: "Dupont Circle, Washington" }, undefined), "Dupont Circle, Washington");
  assert.equal(placeRowLine({ ...dupont, label: "Safeway" }, SCOTT_CIRCLE), "0.3 mi (0.5 km)");
  assert.equal(placeRowLine({ ...dupont, label: "Safeway" }, undefined), "");
  // Under a tenth of a mile, feet.
  assert.equal(placeDistance({ lon: SCOTT_CIRCLE[0], lat: SCOTT_CIRCLE[1] + 0.0005 }, SCOTT_CIRCLE), "180 ft (56 m)");
  assert.equal(placeDistance({ lon: -77.17, lat: 38.88 }, SCOTT_CIRCLE), "7.4 mi (12.0 km)");
});

test("Go's search leans to the start, rounded as the location is; none outside the map", () => {
  assert.deepEqual(startBiasPoint([-77.03652, 38.90771]), [-77.04, 38.91]);
  assert.equal(startBiasPoint(undefined), undefined);
  assert.equal(startBiasPoint(null), undefined);
  assert.equal(startBiasPoint([-74.006, 40.7128]), undefined);
});

test("nothing found says what to try, and the coverage when the query is a city outside it", () => {
  assert.equal(nothingFoundText("Safwey Dupnt"), "Nothing found. Check the spelling, or try a street address.");
  for (const city of ["New York", "new york, ny", "NYC", "Raleigh, NC", "  raleigh  ", "Tampa, FL", "Miami"]) {
    assert.ok(namesCityOutside(city), city);
    assert.equal(nothingFoundText(city), "Nothing found. Check the spelling, or try a street address. RouteMaker covers DC, Maryland, Delaware, Virginia, West Virginia, most of Pennsylvania, South Jersey and Southwest Florida.");
  }
  // A street named for a city is a search like any other; so are the cities the map does cover.
  for (const query of ["New York Ave", "Philadelphia Row", "Richmond Highway", "Baltimore", "Philadelphia", "Philly", "Philadelphia PA", "Harrisburg", "Lancaster, PA", "Washington", "Annapolis", "Pittsburgh", "Richmond, VA", "Charlottesville", "va", "Norfolk, VA", "Virginia Beach", "Roanoke", "Charleston", "Wilmington, DE", "Dover", "Newark", "Ocean City, MD"]) {
    assert.ok(!namesCityOutside(query), query);
  }
  assert.equal(COVERS_LINE, "RouteMaker covers DC, Maryland, Delaware, Virginia, West Virginia, most of Pennsylvania, South Jersey and Southwest Florida.");
});

test("the rows of a kind lead, nearest the start first; the names follow in their own order", () => {
  const kind = { of_kind: true, osm_key: "shop", osm_value: "supermarket" };
  const far = at("Capitol Grocery", "Ward 6", -77.0, 38.89, kind);
  const near = at("Safeway", "Dupont Circle, Washington", -77.0416, 38.9105, kind);
  const named = at("Grocery", "Downtown", -77.0366, 38.9073, { osm_key: "place", osm_value: "hamlet" });
  assert.deepEqual(nearestFirst([far, near, named], SCOTT_CIRCLE, "grocery near me"), [near, far, named]);
  // Near a place named, the server's order is nearest that place.
  assert.deepEqual(nearestFirst([far, near, named], SCOTT_CIRCLE, "grocery in Eastern Market"), [far, near, named]);
});

test("a restroom with no name is called what it is, in the page's language; a named one keeps its name", async () => {
  await loadLanguage("es");
  setLanguageForTest("es");
  try {
    const row = { lon: -77, lat: 38.9, kind: "other", osm_key: "amenity", osm_value: "toilets", of_kind: true };
    const answer = await fetchPlaces("/api/geocode?q=restroom", async () => Response.json({ results: [{ ...row, name: "Restroom", label: "Restroom" }, { ...row, name: "Lodge", label: "Lodge" }], attribution: [] }));
    assert.deepEqual(answer.ok && answer.places.map((p) => [p.name, placeRowLine(p, null)]), [[t("Restroom"), ""], ["Lodge", ""]]);
    assert.notEqual(t("Restroom"), "Restroom");
  } finally {
    setLanguageForTest("en");
  }
});

test("a name with its address keeps the server's order, which puts the place at the address first", () => {
  // Stephen 2026-11-09: the restaurant pasted with its listing name and address.
  const satay = at("Satay Club", "Friendship Heights, Washington", -77.08107, 38.95083, { osm_key: "amenity", osm_value: "restaurant" });
  const nearer = at("Wisconsin Avenue Northwest", "Tenleytown, Washington", -77.0797, 38.9479, { osm_key: "highway", osm_value: "primary" });
  const q = "Satay Club Asian Restaurant & Sushi Bar, 4654 Wisconsin Ave NW, Washington, DC";
  assert.deepEqual(nearestFirst([satay, nearer], [-77.0797, 38.947], q), [satay, nearer]);
  assert.ok(hasStreetAddress(q));
  assert.ok(hasStreetAddress("Satay Club 4654 Wisconsin Ave"));
  assert.ok(hasStreetAddress("1600 pennsylvania"));
  assert.ok(!hasStreetAddress("Route 1 Diner"));
  for (const name of ["Route 1 Diner Bethesda", "Pier 1 Imports Arlington VA", "CVS 24 Hour Pharmacy", "Chipotle, 7th Street NW", "Tysons Corner, 2nd floor", "Bethesda, 20814"]) {
    assert.ok(!hasStreetAddress(name), name);
  }
  assert.ok(!hasStreetAddress("Union Station, Washington, DC"));
});
