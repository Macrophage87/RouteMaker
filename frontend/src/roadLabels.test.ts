// The street names (stressStyle.js, ROAD_LABEL; the owner, 2026-10-20: the names "seem to disappear over the
// colored lanes"): the base map's road-name layers, as this app ships them, read clearly over the stress lines.
import { test } from "node:test";
import assert from "node:assert/strict";
import { layers as protomapsLayers, namedFlavor } from "@protomaps/basemaps";
import { BOUNDARY_LAYER_ID, BOUNDARY_LINE, HIGHWAY_LABEL_MIN_ZOOM, OPENING_MESH_MAX_ZOOM, OTHER_LABEL, SHIELD_MIN_ZOOM, openingViewKeeps, OTHER_LABEL_LAYER_IDS, PLACE_LABEL, PLACE_LABEL_LAYER_IDS, SPOT_LAYER_ID, SPOT_NAME_MIN_ZOOM, ROAD_LABEL, ROAD_LABEL_LAYER_IDS, placeLabelPaint, TRAIL_LABEL, TRAIL_LABEL_LAYER_ID, TRAIL_LABEL_MIN_ZOOM, TRAIL_NAME_TILE_LAYER, contrastRatio, rideRoadLabelField, rideTrailLabelField, roadLabelPaint, stressFilters, trailLabelLayers, trailLabelPaint, withClearRoadLabels, PARK_NAME_FILTER, PARK_NAME_LAYER_ID, PARK_NAME } from "./stressStyle.js";
import { setStressPalette } from "./lib/mapGlue.ts";

type Layer = { id: string; type: string; layout?: Record<string, unknown>; paint?: Record<string, unknown> };
const shipped = (strong: boolean) => withClearRoadLabels(protomapsLayers("protomaps", namedFlavor("light"), { lang: "en" }), strong) as Layer[];

test("road names: both base map name layers are restyled, and only they, the place names, the other labels and the boundaries", () => {
  // The state and county lines split the base map's boundaries layer in three (boundaryLines.test.ts).
  const split = new Set([BOUNDARY_LAYER_ID, BOUNDARY_LINE.state.id, BOUNDARY_LINE.county.id]);
  const before = (protomapsLayers("protomaps", namedFlavor("light"), { lang: "en" }) as Layer[]).filter((l) => !split.has(l.id));
  // The big parks' names are a layer of the app's own, last (stressStyle.js parkNameLayer), and so are the spots' (below).
  const after = shipped(false).filter((l) => !split.has(l.id) && l.id !== PARK_NAME_LAYER_ID && l.id !== SPOT_LAYER_ID);
  assert.equal(after.length, before.length);
  for (const id of ROAD_LABEL_LAYER_IDS) assert.ok(before.some((l) => l.id === id), `${id} is in the base map`);
  after.forEach((layer, i) => {
    if (ROAD_LABEL_LAYER_IDS.includes(layer.id)) {
      assert.deepEqual(layer.layout?.["text-font"], [ROAD_LABEL.font]);
      assert.equal(layer.layout?.["text-size"], ROAD_LABEL.size);
      assert.ok(ROAD_LABEL.size > (before[i].layout?.["text-size"] as number), "a size larger than the base map's");
      // The placement is the base map's own; so is the filter, but for the motorways (HIGHWAY_LABEL_MIN_ZOOM). The name is
      // shortened since 2026-12-24 (the owner): the next test.
      if (layer.id !== "roads_labels_major") assert.deepEqual((layer as { filter?: unknown }).filter, (before[i] as { filter?: unknown }).filter);
    } else if (OTHER_LABEL_LAYER_IDS.includes(layer.id)) {
      assert.deepEqual(layer.layout?.["text-field"], before[i].layout?.["text-field"]);
      // The places leave out the big parks, which their own layer names (PARK_NAME_FILTER), and restrooms and water, which the Water and restrooms layer draws.
      const filter = layer.id === "pois" ? ["all", (before[i] as { filter?: unknown }).filter ?? true, ["!", PARK_NAME_FILTER], ["!", ["in", ["get", "kind"], ["literal", ["toilets", "drinking_water"]]]]] : (before[i] as { filter?: unknown }).filter;
      if (layer.id !== "roads_shields") assert.deepEqual((layer as { filter?: unknown }).filter, filter);
    } else if (PLACE_LABEL_LAYER_IDS.includes(layer.id)) {
      // Only the face, size, case and spacing change: the name, placement and icon are the base map's. The filters are
      // expressions since 2026-12-24, the spots nobody lives in apart: "a spot nobody lives in", below.
      const restyled = ["text-font", "text-size", "text-transform", "text-letter-spacing"];
      const keep = (l: Layer) => Object.fromEntries(Object.entries(l.layout ?? {}).filter(([k]) => !restyled.includes(k)));
      assert.deepEqual(keep(layer), keep(before[i]));
    } else if (layer.id === "roads_oneway") {
      // The arrows grow with the street lines under them from z16 (2026-12-24), and change in nothing else.
      const { "icon-size": size, ...layout } = layer.layout ?? {};
      assert.deepEqual({ ...layer, layout }, before[i]);
      assert.deepEqual(size, ["interpolate", ["linear"], ["zoom"], 16, 1, 18, 1.44]);
    } else {
      assert.deepEqual(layer, before[i]);
    }
  });
});

// The owner, 2026-12-24: short street names everywhere on the map, the trails' as written.
test("street names are short in Plan and Go; a path's stays as written, one in another script keeps the base map's", async () => {
  const { expression } = await import("@maplibre/maplibre-gl-style-spec");
  const before = protomapsLayers("protomaps", namedFlavor("light"), { lang: "en" }) as Layer[];
  for (const id of ROAD_LABEL_LAYER_IDS) {
    const says = (layers: Layer[]) => {
      const field = expression.createExpression(layers.find((l) => l.id === id)!.layout!["text-field"] as never, { type: "formatted" } as never);
      assert.equal(field.result, "success");
      return (properties: object) => String((field.value as unknown as { evaluate: (g: object, f: object) => unknown }).evaluate({ zoom: 15 }, { properties }));
    };
    const [base, now] = [says(before), says(shipped(false))];
    assert.equal(now({ kind: "major_road", name: "14th Street Northwest" }), "14th St NW");
    assert.equal(now({ kind: "minor_road", name: "Calle Ocho", "name:en": "Southwest 8th Street" }), "Southwest 8th St");
    assert.equal(now({ kind: "path", name: "Mount Vernon Trail" }), "Mount Vernon Trail");
    assert.equal(now({ kind: "minor_road" }), "", "no name, no words");
    for (const other of [
      { kind: "minor_road", name: "ሐዲስ Street", script: "Ethiopic", "name:en": "New Street" },
      { kind: "minor_road", name: "中山路", script: "Han" },
    ]) {
      assert.equal(now(other), base(other));
      assert.notEqual(now(other), "");
    }
  }
});

test("a spot nobody lives in waits for zoom 13, and then gives way to a landmark; a town does neither", async () => {
  const { featureFilter } = await import("@maplibre/maplibre-gl-style-spec");
  const layers = shipped(false) as (Layer & { filter?: unknown; minzoom?: number })[];
  const at = (id: string) => layers.findIndex((l) => l.id === id);
  const names = (id: string, kind_detail: string, zoom: number) =>
    zoom >= (layers[at(id)].minzoom ?? 0) &&
    featureFilter(layers[at(id)].filter as never, `${id}.filter`).filter({ zoom } as never, { type: 1, properties: { kind: "locality", kind_detail } } as never);
  assert.equal(SPOT_NAME_MIN_ZOOM, 13);
  for (const spot of ["locality", "farm"]) {
    for (const zoom of [8, 12.9, 13, 16]) assert.equal(names("places_locality", spot, zoom), false, `${spot} is no town`);
    assert.equal(names(SPOT_LAYER_ID, spot, 12.9), false);
    assert.equal(names(SPOT_LAYER_ID, spot, 13), true);
  }
  for (const town of ["city", "town", "village", "hamlet"]) {
    assert.equal(names("places_locality", town, 8), true, town);
    assert.equal(names(SPOT_LAYER_ID, town, 16), false, `${town} is named once`);
  }
  // "United States Capitol" over the spot "Capitol Hill": the higher layer is placed first.
  assert.ok(at(SPOT_LAYER_ID) < at("pois") && at("pois") < at("places_locality"));
});

test("road names: dark text on a white halo wide enough to cover a stress line, stronger with the switch", () => {
  for (const strong of [false, true]) {
    const paint = roadLabelPaint(strong);
    assert.equal(paint["text-halo-color"], "#ffffff");
    // A street's colour, and a path's in the trail names' purple (2026-10-21).
    const [, isPath, path, street] = paint["text-color"] as [string, unknown, string, string];
    assert.deepEqual(isPath, ["==", ["get", "kind"], "path"]);
    assert.equal(path, strong ? TRAIL_LABEL.strongColor : TRAIL_LABEL.color);
    assert.equal(street, strong ? ROAD_LABEL.strongColor : ROAD_LABEL.color);
    for (const colour of [street, path]) {
      const ratio = contrastRatio(colour, paint["text-halo-color"]);
      assert.ok(ratio >= (strong ? 15 : 7), `${strong ? "strong" : "plain"} text ${ratio.toFixed(2)}:1 on its halo`);
    }
    // MapLibre draws a halo up to a quarter of the text size: the ride's size with the switch (2026-12-24, lib/rideLabelSize.ts).
    assert.ok(paint["text-halo-width"] >= 2 && paint["text-halo-width"] <= (strong ? ROAD_LABEL.rideSize : ROAD_LABEL.size) / 4);
    for (const layer of shipped(strong).filter((l) => ROAD_LABEL_LAYER_IDS.includes(l.id))) assert.deepEqual({ ...layer.paint, ...paint }, layer.paint);
  }
  assert.ok(roadLabelPaint(true)["text-halo-width"] > roadLabelPaint(false)["text-halo-width"]);
});

test("road names: the switch repaints them in place", () => {
  const set: Record<string, Record<string, unknown>> = {};
  const map = {
    getLayer: (id: string) => (ROAD_LABEL_LAYER_IDS.includes(id) ? { id } : undefined),
    setPaintProperty: (id: string, name: string, value: unknown) => {
      (set[id] ??= {})[name] = value;
    },
  };
  setStressPalette(map as never);
  for (const id of ROAD_LABEL_LAYER_IDS) assert.deepEqual(set[id], roadLabelPaint());
});

test("a ride's street names are shortened as on the cue card", async () => {
  const { expression } = await import("@maplibre/maplibre-gl-style-spec");
  const field = expression.createExpression(rideRoadLabelField(), { type: "string" } as never);
  assert.equal(field.result, "success");
  const shown = (name: string) => (field.value as { evaluate: (g: object, f: object) => string }).evaluate({ zoom: 15 }, { properties: { name } });
  assert.equal(shown("R Street Northwest"), "R St NW");
  assert.equal(shown("Florida Avenue Northeast"), "Florida Ave NE");
  assert.equal(shown("East-West Highway"), "East-West Hwy");
  assert.equal(shown("Northwest Branch Trail"), "Northwest Branch Trl");
  assert.equal(shown("The Mall"), "The Mall");
  assert.equal(shown("Street"), "Street");
  assert.equal(shown("Constitution Avenue NW"), "Constitution Ave NW");
  assert.equal(shown("Main St"), "Main St");
});

test("a ride's street name in another script, with no English name, keeps the base map's field", async () => {
  const { expression } = await import("@maplibre/maplibre-gl-style-spec");
  const field = expression.createExpression(rideRoadLabelField(["get", "name"]), { type: "string" } as never);
  assert.equal(field.result, "success");
  const shown = (properties: object) => (field.value as { evaluate: (g: object, f: object) => string }).evaluate({ zoom: 15 }, { properties });
  assert.equal(shown({ name: "Rue Street", script: "Han" }), "Rue Street");
  assert.equal(shown({ name: "R Street Northwest" }), "R St NW");
});

// The owner, 2026-10-21: "Make the neighborhood names also in bold an with the same font so they are readable. Cities too."
type Stops = (string | number | string[])[];
const sizeAt = (size: Stops, zoom: number): number => {
  const stops = size.slice(3) as number[];
  for (let k = 0; k < stops.length; k += 2) if (zoom <= stops[k]) return k === 0 ? stops[1] : stops[k - 1] + ((stops[k + 1] - stops[k - 1]) * (zoom - stops[k - 2])) / (stops[k] - stops[k - 2]);
  return stops[stops.length - 1];
};

test("place names: the shipped style validates", async () => {
  const { validateStyleMin } = await import("@maplibre/maplibre-gl-style-spec");
  const layers = shipped(false).filter((l) => PLACE_LABEL_LAYER_IDS.includes(l.id));
  const style = { version: 8, glyphs: "https://x/{fontstack}/{range}.pbf", sources: { protomaps: { type: "vector", url: "https://x/t.json" } }, layers };
  assert.deepEqual(validateStyleMin(style as never), []);
});

test("place names: neighbourhoods and towns in the street names' family, heavier, on the white halo", () => {
  const before = protomapsLayers("protomaps", namedFlavor("light"), { lang: "en" }) as Layer[];
  for (const id of PLACE_LABEL_LAYER_IDS.filter((id: string) => id !== SPOT_LAYER_ID)) assert.ok(before.some((l) => l.id === id), `${id} is in the base map`);
  assert.equal(PLACE_LABEL.font, "Atkinson Hyperlegible Next ExtraBold");
  for (const strong of [false, true]) {
    for (const layer of shipped(strong).filter((l) => PLACE_LABEL_LAYER_IDS.includes(l.id))) {
      assert.deepEqual(layer.layout?.["text-font"], [PLACE_LABEL.font]);
      // A town in mixed case; a neighbourhood in small capitals, apart from a street name.
      const town = layer.id !== "places_subplace";
      assert.equal(layer.layout?.["text-transform"], town ? "none" : "uppercase");
      assert.equal(layer.layout?.["text-letter-spacing"], town ? 0 : 0.04);
      const paint = placeLabelPaint(layer.id, strong);
      assert.deepEqual({ ...layer.paint, ...paint }, layer.paint);
      const ratio = contrastRatio(paint["text-color"], paint["text-halo-color"]);
      assert.ok(ratio >= (strong ? 15 : 7), `${layer.id} ${ratio.toFixed(2)}:1 on its halo`);
      assert.ok(paint["text-halo-width"] >= 2 && paint["text-halo-width"] <= (strong ? 13 : 11) / 4, "MapLibre draws a halo up to a quarter of the smallest size: with the switch 15 px, in a ride 13 px from zoom 14");
    }
  }
  assert.ok(placeLabelPaint("places_subplace", true)["text-halo-width"] > placeLabelPaint("places_subplace", false)["text-halo-width"]);
});

test("place names: a town reads above a neighbourhood, both under the station names' 18 px", () => {
  for (const zoom of [12, 13, 14, 16, 18]) {
    const town = sizeAt(PLACE_LABEL.town.size as Stops, zoom);
    const large = sizeAt(PLACE_LABEL.town.largeSize as Stops, zoom);
    const hood = sizeAt(PLACE_LABEL.neighbourhood.size as Stops, zoom);
    assert.ok(town > hood, `zoom ${zoom}: town ${town} over neighbourhood ${hood}`);
    assert.ok(large >= town, `zoom ${zoom}: a large town ${large} at least a town's ${town}`);
    assert.ok(large < 18, `zoom ${zoom}: town ${large} under a station's 18 px`);
    assert.ok(hood >= 11 && hood < ROAD_LABEL.size, `zoom ${zoom}: capitals ${hood} under a street name's ${ROAD_LABEL.size}`);
  }
  const locality = shipped(false).find((l) => l.id === "places_locality");
  // One zoom ramp at the top (MapLibre allows no other), the rank picking each stop's size.
  const size = locality?.layout?.["text-size"] as unknown[];
  assert.deepEqual(size.slice(0, 3), ["interpolate", ["linear"], ["zoom"]]);
  for (let k = 3; k < size.length; k += 2) {
    const zoom = size[k] as number;
    const [, isLarge, large, small] = size[k + 1] as [string, unknown, number, number];
    assert.deepEqual(isLarge, [">=", ["coalesce", ["get", "population_rank"], 0], PLACE_LABEL.largeTownRank]);
    assert.equal(large, sizeAt(PLACE_LABEL.town.largeSize as Stops, zoom));
    assert.equal(small, sizeAt(PLACE_LABEL.town.size as Stops, zoom));
  }
  // The stops written out, so a fault shared by the style and sizeAt shows.
  const isLarge = [">=", ["coalesce", ["get", "population_rank"], 0], 9];
  assert.deepEqual(size.slice(3), [8, ["case", isLarge, 15, 13], 11, ["case", isLarge, 17, 15], 14, ["case", isLarge, 17, 16], 17, ["case", isLarge, 17, 17]]);
  assert.ok(contrastRatio(PLACE_LABEL.town.color, "#ffffff") > contrastRatio(PLACE_LABEL.neighbourhood.color, "#ffffff"));
});

test("place names: the switch repaints them in place", () => {
  const set: Record<string, Record<string, unknown>> = {};
  const map = {
    getLayer: (id: string) => (PLACE_LABEL_LAYER_IDS.includes(id) ? { id } : undefined),
    setPaintProperty: (id: string, name: string, value: unknown) => {
      (set[id] ??= {})[name] = value;
    },
  };
  setStressPalette(map as never);
  for (const id of PLACE_LABEL_LAYER_IDS) assert.deepEqual(set[id], placeLabelPaint(id));
});

// THE MAJOR TRAILS' NAMES (the owner, 2026-10-21: "Major off road bike trails like the Metropolitan Branch Trail should be
// named on the map."): the tiles' `trail_name`, along the line, from the zoom every street comes in at, in the street
// names' face, size and halo, in the path rails' purple.
test("trail names: along each major trail from zoom 10 (\"label the long ones\"), in the street names' face and size", () => {
  const [layer] = trailLabelLayers("s", "weekday_offpeak", false) as Layer[] & { minzoom?: number; filter?: unknown }[];
  assert.equal(layer.id, TRAIL_LABEL_LAYER_ID);
  assert.equal(layer.type, "symbol");
  assert.equal((layer as { minzoom?: number }).minzoom, TRAIL_LABEL_MIN_ZOOM);
  assert.equal(TRAIL_LABEL_MIN_ZOOM, 10);
  assert.equal(layer.layout?.["symbol-placement"], "line");
  assert.deepEqual(layer.layout?.["text-field"], ["get", "trail_name"]);
  assert.deepEqual(layer.layout?.["text-font"], [ROAD_LABEL.font]);
  assert.equal(layer.layout?.["text-size"], ROAD_LABEL.size);
  assert.deepEqual(layer.paint, trailLabelPaint(false));
  assert.deepEqual((layer as { filter?: unknown }).filter, stressFilters("weekday_offpeak")[TRAIL_LABEL_LAYER_ID]);
  // 2026-11-04 ("If anything more labeling on the longer distance trails"): from the tiles' joined line per name, not
  // the stress layer's short pieces, and bending as far as MapLibre's own 45 degrees (30 placed almost none).
  assert.equal((layer as { "source-layer"?: string })["source-layer"], TRAIL_NAME_TILE_LAYER);
  assert.equal(TRAIL_NAME_TILE_LAYER, "trail_names");
  assert.equal(layer.layout?.["text-max-angle"], 45);
});

test("trail names with no blaze: the street names' color on their white halo, darker with the switch", () => {
  for (const strong of [false, true]) {
    const paint = trailLabelPaint(strong);
    // A name's own colour and halo, where it has no blaze (blazeLabels.test.ts holds the blazes').
    const colour = (paint["text-color"] as string[]).at(-1) as string;
    const halo = (paint["text-halo-color"] as string[]).at(-1) as string;
    assert.equal(halo, ROAD_LABEL.halo);
    assert.equal(paint["text-halo-width"], roadLabelPaint(strong)["text-halo-width"]);
    const ratio = contrastRatio(colour, halo);
    assert.ok(ratio >= (strong ? 15 : 7), `${strong ? "strong" : "plain"} ${ratio.toFixed(2)}:1`);
    // The owner, 2026-12-21: "No blaze should get the standard black on white".
    assert.equal(colour, strong ? ROAD_LABEL.strongColor : ROAD_LABEL.color);
  }
});

test("trail names: only a way that carries one, in every ride time", async () => {
  const { featureFilter } = await import("@maplibre/maplibre-gl-style-spec");
  for (const when of ["weekend", "weekday_rush", "weekday_offpeak", "night"]) {
    const filter = featureFilter(stressFilters(when)[TRAIL_LABEL_LAYER_ID] as never, `layers[${TRAIL_LABEL_LAYER_ID}].filter`);
    const draws = (properties: Record<string, unknown>) => filter.filter({ zoom: 14 } as never, { type: 2, properties, geometry: [] } as never);
    assert.equal(draws({ tier: 1, facility: "path", trail_name: "Metropolitan Branch Trail" }), true, when);
    assert.equal(draws({ tier: 1, facility: "path" }), false, when);
  }
});

test("a ride's trail names are shortened as the street names are", async () => {
  const { expression } = await import("@maplibre/maplibre-gl-style-spec");
  const field = expression.createExpression(rideTrailLabelField(), { type: "string" } as never);
  assert.equal(field.result, "success");
  const shown = (trail_name: string) => (field.value as { evaluate: (g: object, f: object) => string }).evaluate({ zoom: 15 }, { properties: { trail_name, name: "Other" } });
  assert.equal(shown("Rock Creek Trail"), "Rock Creek Trl");
  assert.equal(shown("Metropolitan Branch Trail"), "Metropolitan Branch Trl");
  assert.equal(shown("Anacostia Riverwalk"), "Anacostia Riverwalk");
});

// The owner, 2026-10-21, of the base map's other small, light labels: "All into stret name style."
test("other labels: park, water, island and house names in the street names' face on their white halo, 7:1 or more", () => {
  const before = protomapsLayers("protomaps", namedFlavor("light"), { lang: "en" }) as Layer[];
  for (const id of OTHER_LABEL_LAYER_IDS) assert.ok(before.some((l) => l.id === id), `${id} is in the base map`);
  for (const layer of shipped(false).filter((l) => OTHER_LABEL_LAYER_IDS.includes(l.id))) {
    assert.deepEqual(layer.layout?.["text-font"], [ROAD_LABEL.font], layer.id);
    if (layer.id === "roads_shields") {
      // The number still fits its shield: both grown by the same factor.
      const base = before.find((l) => l.id === layer.id)!;
      const grown = (key: string) => (layer.layout?.[key] as number) / (base.layout?.[key] as number);
      assert.ok(Math.abs(grown("text-size") - grown("icon-size")) < 1e-9, `text ${grown("text-size")}, shield ${grown("icon-size")}`);
      continue;
    }
    assert.equal(layer.layout?.["text-size"], layer.id === "address_label" ? OTHER_LABEL.addressSize : ROAD_LABEL.size);
    assert.equal(layer.layout?.["text-letter-spacing"], 0);
    assert.equal(layer.paint?.["text-halo-color"], "#ffffff");
    const width = layer.paint?.["text-halo-width"] as number;
    assert.ok(width >= 2 && width <= (layer.layout?.["text-size"] as number) / 4, `${layer.id} halo ${width}`);
    const colour = layer.paint?.["text-color"];
    const colours = typeof colour === "string" ? [colour] : (colour as unknown[]).filter((c): c is string => typeof c === "string" && c.startsWith("#"));
    assert.ok(colours.length > 0);
    for (const c of colours) assert.ok(contrastRatio(c, "#ffffff") >= 7, `${layer.id} ${c} ${contrastRatio(c, "#ffffff").toFixed(2)}:1`);
  }
});

test("other labels: the shipped style validates", async () => {
  const { validateStyleMin } = await import("@maplibre/maplibre-gl-style-spec");
  const layers = shipped(false).filter((l) => OTHER_LABEL_LAYER_IDS.includes(l.id));
  const style = { version: 8, glyphs: "https://x/{fontstack}/{range}.pbf", sources: { protomaps: { type: "vector", url: "https://x/t.json" } }, layers };
  assert.deepEqual(validateStyleMin(style as never), []);
});

// The owner, 2026-10-21: "having those huge highway names are silly, bikes don't use highways. Only show when zoomed further in."
test("motorways: no name or route shield until HIGHWAY_LABEL_MIN_ZOOM; a major road's as the base map has them", async () => {
  const { featureFilter } = await import("@maplibre/maplibre-gl-style-spec");
  const before = protomapsLayers("protomaps", namedFlavor("light"), { lang: "en" }) as (Layer & { filter?: unknown })[];
  const after = shipped(false) as (Layer & { filter?: unknown })[];
  assert.equal(HIGHWAY_LABEL_MIN_ZOOM, 14);
  const road = (kind: string, more: Record<string, unknown> = {}) => ({ type: 2, properties: { kind, name: "I-395", shield_text: "395", network: "US:I", ...more } });
  for (const id of ["roads_labels_major", "roads_shields"]) {
    const shown = featureFilter(after.find((l) => l.id === id)!.filter as never, "layers[0].filter");
    const base = featureFilter(before.find((l) => l.id === id)!.filter as never, "layers[0].filter");
    for (const zoom of [11, 12, 13]) {
      assert.equal(shown.filter({ zoom }, road("highway") as never), false, `${id}: a motorway at z${zoom}`);
      assert.equal(shown.filter({ zoom }, road("major_road") as never), base.filter({ zoom }, road("major_road") as never), `${id}: a major road at z${zoom}`);
      assert.equal(shown.filter({ zoom }, road("major_road") as never), true, `${id}: a major road at z${zoom}`);
    }
    for (const zoom of [14, 16]) assert.equal(shown.filter({ zoom }, road("highway") as never), true, `${id}: a motorway at z${zoom}`);
    for (const kind of ["minor_road", "path"]) assert.equal(shown.filter({ zoom: 16 }, road(kind) as never), base.filter({ zoom: 16 }, road(kind) as never), `${id}: ${kind}`);
  }
  const { validateStyleMin } = await import("@maplibre/maplibre-gl-style-spec");
  const layers = after.filter((l) => ["roads_labels_major", "roads_shields"].includes(l.id));
  const style = { version: 8, glyphs: "https://x/{fontstack}/{range}.pbf", sources: { protomaps: { type: "vector", url: "https://x/t.json" } }, layers };
  assert.deepEqual(validateStyleMin(style as never), []);
});

// The owner, 2026-11-07, of the opening view (OPENING_ZOOM 11.2): "it very much looks messsy".
test("opening view: no route shield before SHIELD_MIN_ZOOM", () => {
  assert.equal(SHIELD_MIN_ZOOM, 13);
  const shields = shipped(false).find((l) => l.id === "roads_shields") as Layer & { minzoom?: number };
  assert.equal(shields.minzoom, SHIELD_MIN_ZOOM);
  assert.equal(shipped(true).find((l) => l.id === "roads_shields")!.minzoom, SHIELD_MIN_ZOOM);
});

test("opening view: a busier bikeshare street with no path or protected lane waits for z12; the trails and named corridors stay", async () => {
  const { featureFilter } = await import("@maplibre/maplibre-gl-style-spec");
  assert.equal(OPENING_MESH_MAX_ZOOM, 12);
  const keeps = featureFilter(openingViewKeeps as never, "keeps");
  const line = (properties: Record<string, unknown>) => ({ type: 2, properties }) as never;
  const mesh = line({ popular: 2, facility: "lane", tier: 3 });
  assert.equal(keeps.filter({ zoom: 11 }, mesh), false);
  assert.equal(keeps.filter({ zoom: 11 }, line({ popular: 2, tier: 2 })), false);
  assert.equal(keeps.filter({ zoom: 12 }, mesh), true);
  for (const kept of [
    { popular: 2, facility: "path" },
    { popular: 2, facility: "protected" },
    { popular: 2, facility: "lane", trail_name: "15th Street" },
    { popular: 3, facility: "lane" },
    { popular: 1 },
    { facility: "path" },
    { popular: 2, tier: 1, car_free: "weekday_offpeak" },
    { calm: true, tier: 1 },
    { overview: 4, tier: 3 },
  ]) assert.equal(keeps.filter({ zoom: 11 }, line(kept)), true, JSON.stringify(kept));
  // Every stress line and rail layer carries it: a feature the layer draws at z12 is left out at z11.
  const filters = stressFilters("weekday_offpeak") as Record<string, unknown[]>;
  const cases: [string, Record<string, unknown>][] = [
    ["stress-2", { popular: 2, facility: "lane", tier: 2 }],
    ["stress-casing-2", { popular: 2, facility: "lane", tier: 2 }],
    ["stress-3", { popular: 2, tier: 3 }],
    ["stress-ring-3", { popular: 2, tier: 3 }],
    ["stress-unpaved-2", { popular: 2, tier: 2, unpaved: true }],
    ["facility-lane", { popular: 2, facility: "lane", tier: 2 }],
    ["facility-lane-busy", { popular: 2, facility: "lane", tier: 3 }],
  ];
  for (const [id, properties] of cases) {
    const f = featureFilter(filters[id] as never, id);
    assert.equal(f.filter({ zoom: 12 }, line(properties)), true, `${id} at z12`);
    assert.equal(f.filter({ zoom: 11 }, line(properties)), false, `${id} at z11`);
  }
  // A road closed to cars now draws as a path at z11 still.
  const carFree = { popular: 2, facility: "lane", tier: 3, car_free: "weekday_offpeak" };
  const path = featureFilter(filters["stress-1"] as never, "stress-1");
  assert.equal(path.filter({ zoom: 12 }, line(carFree)), true);
  assert.equal(path.filter({ zoom: 11 }, line(carFree)), true);
});

// The owner's yes to the map look audit, 2026-12-24: at z8 the map was hundreds of scraps under 40 px.
test("zoomed out past z10 only the named trails, the top corridors and the roads closed to cars draw, on every line layer", async () => {
  const { featureFilter } = await import("@maplibre/maplibre-gl-style-spec");
  const filters = stressFilters("weekend") as Record<string, unknown[]>;
  const long: Record<string, unknown>[] = [{ trail_name: "W&OD Trail" }, { popular: 3 }, { car_free: "weekend" }, { car_free_only: "weekend" }];
  let layers = 0;
  for (const [id, filter] of Object.entries(filters)) {
    if (!/^(stress|facility)-/.test(id)) continue;
    const draws = (properties: Record<string, unknown>, zoom: number) => featureFilter(filter as never, id).filter({ zoom } as never, { type: 2, properties } as never);
    // Every kind of way a layer draws at z10: none of them at z9 unless it is a long one.
    for (const tier of [1, 2, 3, 4, 5])
      for (const facility of ["none", "path", "protected", "lane"])
        for (const more of [{}, { unpaved: true }, { half: true }, { trail: true }, { calm: true }, { popular: 1 }]) {
          const way = { tier, facility, ...more };
          if (!draws(way, 10)) continue;
          layers |= 1;
          assert.equal(draws(way, 9), false, `${id} ${JSON.stringify(way)}`);
          for (const kept of long) assert.equal(draws({ ...way, ...kept }, 9), draws({ ...way, ...kept }, 10), `${id} ${JSON.stringify(kept)}`);
        }
  }
  assert.equal(layers, 1);
});

test("park names: every named green place is named, over the neighbourhoods and under the towns, once", async () => {
  const { featureFilter } = await import("@maplibre/maplibre-gl-style-spec");
  // The owner, 2026-11-12: "Rock Creek Park isn't labeled, but the neighborhoods are."
  const layers = shipped(false);
  const at = layers.findIndex((l) => l.id === PARK_NAME_LAYER_ID);
  const parks = layers[at] as Layer & { filter?: unknown; "source-layer"?: string };
  assert.equal(layers[at - 1].id, "places_subplace");
  assert.ok(layers.findIndex((l) => l.id === "places_locality") > at, "a town's name still wins");
  assert.equal(parks["source-layer"], "pois");
  const drawn = (layer: { filter?: unknown; id: string }, kind: string, minZoom: number, zoom: number) =>
    featureFilter(layer.filter as never, `layers.${layer.id}.filter`).filter({ zoom } as never, { type: 1, properties: { kind, min_zoom: minZoom } } as never);
  // Rock Creek Park (national_park, min_zoom 10) from zoom 10.
  assert.ok(drawn(parks, "national_park", 10, 10));
  assert.ok(!drawn(parks, "national_park", 10, 9));
  assert.ok(drawn(parks, "nature_reserve", 11, 12));
  // The owner, 2026-11-13: "Treat large parks and cemeteries like neighborhoods", "Also golf courses. but at a lower
  // level. Essentially anywhere there's a bunch of green, explain why". Druid Hill Park (park, min_zoom 13) from 13;
  // every green place from its own min_zoom; a golf course only from zoom 15.
  assert.ok(drawn(parks, "park", 13, 13));
  assert.ok(!drawn(parks, "park", 13, 12));
  assert.ok(drawn(parks, "park", 15, 15));
  assert.ok(drawn(parks, "cemetery", 13, 13));
  assert.ok(!drawn(parks, "cemetery", 15, 14));
  assert.ok(drawn(parks, "forest", 14, 14));
  assert.ok(!drawn(parks, "golf_course", 13, 14));
  assert.ok(drawn(parks, "golf_course", 13, 15));
  assert.ok(!drawn(parks, "parking", 13, 15));
  const pois = layers.find((l) => l.id === "pois") as { filter?: unknown; id: string };
  assert.ok(!drawn(pois, "park", 11, 13), "not named twice");
  assert.ok(!drawn(pois, "park", 14, 15), "not named twice");
  assert.ok(drawn(pois, "cafe", 14, 15));
  // The Water and restrooms layer draws these, private ones left out (the owner, 2026-12-25).
  for (const kind of ["toilets", "drinking_water"]) assert.ok(!drawn(pois, kind, 14, 17), kind);
  assert.equal(parks.paint?.["text-color"], PARK_NAME.color);
  const dark = withClearRoadLabels(protomapsLayers("protomaps", namedFlavor("dark"), { lang: "en" }), false, true) as Layer[];
  assert.equal(dark.find((l) => l.id === PARK_NAME_LAYER_ID)!.paint?.["text-color"], PARK_NAME.darkColor);
});
