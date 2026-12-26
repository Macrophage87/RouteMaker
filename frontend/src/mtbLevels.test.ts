// OWNER-DECISIONS 456, 456a-c (docs/MTB-TOPO-PLAN.md, slice 2): the mountain-bike trail layer draws each
// difficulty level (the tiles' `mtb_level`, 1-4) in its colour - green, blue, black, red - as a solid line on a shared
// white edge (since v0.6.0, the owner's report of 2026-10-12: "Mountain bike trails seem plotted but don't show up very
// well"; before, a 2 px line), with a trail sign of its own shape along it (since v0.45.0, the owner, 2026-12-20: "The
// dashes in the mtb trails look a bit clunky"; before, dashes over dark cross-ticks), so the colour is never the
// only cue and no level looks like a routable line (452a); an unrated trail is brown; each colour is 3:1 or more
// from every surface of the base map (as MTB_TRAIL is) and 4.5:1 on its edge; and no level is drawn by a
// routable layer.
import { test } from "node:test";
import assert from "node:assert/strict";
import * as spec from "@maplibre/maplibre-gl-style-spec";
import { baseSurfaces } from "./testSupport/baseSurfaces.ts";
import {
  FACILITIES,
  MTB_LABEL,
  MTB_LABEL_LAYER_ID,
  MTB_LABEL_MIN_ZOOM,
  MTB_LAYER_IDS,
  MTB_LINE_LAYER_IDS,
  MTB_ATV_EDGE,
  MTB_HALO,
  mtbEdgeColor,
  MTB_SIGN,
  MTB_SIGN_LAYER_ID,
  MTB_AREA_LAYER_ID,
  MTB_LEVEL,
  MTB_LEVELS,
  MTB_MIN_ZOOM,
  MTB_TRAIL,
  MTB_TRAIL_LAYER_ID,
  ROAD_LABEL,
  contrastRatio,
  isMtbLayerId,
  mtbLevelCasingLayerId,
  mtbLevelLayerId,
  mtbLabelColor,
  mtbLabelLayers,
  mtbLevelPaint,
  mtbOverviewPaint,
  mtbSignImageId,
  mtbSignLayers,
  mtbSigns,
  mtbTrailLayers,
  mtbTrailPaint,
  setAccessibility,
  stressFilters,
  stressOverlayLayers,
} from "./stressStyle.js";
import { paintAt } from "./testSupport/paintAt.ts";

type Layer = { id: string; filter?: unknown; type: string; minzoom?: number; paint: Record<string, unknown> };
type Shape = (typeof MTB_LEVELS)[number];

function draws(filter: unknown, id: string, properties: Record<string, unknown>): boolean {
  const compiled = spec.featureFilter(filter as never, `layers[${id}].filter`).filter;
  return compiled({ zoom: 14 } as never, { type: 2, properties, geometry: [] } as never);
}

const WHENS = ["weekday_offpeak", "weekday_rush", "weekend"];

test("four levels, the owner's colours and names, in order", () => {
  assert.deepEqual(
    MTB_LEVELS.map((l: Shape) => [l.level, l.name, l.color]),
    [
      // Darker than the starting #2e7d32, which was 3.0009:1 on the base map's scrub (review of slice 2).
      [1, "green", "#28702c"],
      [2, "blue", "#1565c0"],
      [3, "black", "#1c1917"],
      [4, "red", "#c62828"],
    ],
  );
  assert.deepEqual(
    MTB_LEVELS.map((l: Shape) => l.scale),
    ["S1 or IMBA 1", "S2 or IMBA 2", "S3 or IMBA 3", "S4 or above, or IMBA 4 or above"],
  );
});

test("each level's colour is at least 3:1 from every surface of the base map, with margin, and 4.5:1 on its white edge", () => {
  const found = baseSurfaces();
  assert.ok(Object.keys(found).length >= 20 && "park_b" in found && "water" in found && "wood_b" in found, JSON.stringify(found));
  for (const shape of MTB_LEVELS as Shape[]) {
    const failures = Object.entries(found)
      .map(([name, hex]) => [name, contrastRatio(shape.color, hex)] as const)
      .filter(([, ratio]) => ratio < 3)
      .map(([name, ratio]) => `${name} ${ratio.toFixed(2)}:1`);
    assert.deepEqual(failures, [], `level ${shape.level} ${shape.color}`);
    // Where the edge is narrow (a sharp bend at z14) the line meets the base map, so no colour sits at the bar's edge.
    const lowest = Math.min(...Object.values(found).map((hex) => contrastRatio(shape.color, hex)));
    assert.ok(lowest >= 3.25, `level ${shape.level}: lowest ${lowest.toFixed(2)}:1`);
    // The light roads a trail crosses too.
    for (const road of ["minor_a", "minor_b", "minor_service"]) if (road in found) assert.ok(contrastRatio(shape.color, found[road]) >= 3, `level ${shape.level} on ${road}`);
  }
  // The gaps and either side show the white edge.
  for (const shape of MTB_LEVELS as Shape[]) assert.ok(contrastRatio(shape.color, MTB_HALO.color) >= 4.5, `level ${shape.level} on white`);
});

// The owner, 2026-12-26: "For shared ATV trails on the map with mountain bike trails, where the map is a line and symbol on
// white, have that white be a caution yellow."
test("a trail shared with ATVs has a yellow edge, every other a white one; each line and sign color is 3:1 or more on the yellow", () => {
  const casings = (mtbTrailLayers("stress") as Layer[]).filter((l) => l.id.includes("casing"));
  assert.equal(casings.length, 5);
  for (const casing of casings) {
    assert.equal(paintAt(casing as never, "line-color", { mtb: true, atv: true }, 14), MTB_ATV_EDGE, casing.id);
    assert.equal(paintAt(casing as never, "line-color", { mtb: true }, 14), MTB_HALO.color, casing.id);
  }
  for (const color of [...(MTB_LEVELS as Shape[]).map((l) => l.color), MTB_TRAIL.color, MTB_TRAIL.strongColor]) assert.ok(contrastRatio(color, MTB_ATV_EDGE) >= 3, `${color}: ${contrastRatio(color, MTB_ATV_EDGE).toFixed(2)}:1`);
});

test("each level has a trail sign of its own shape, named in words for the legend; the unrated trails a ring", () => {
  assert.deepEqual(
    MTB_LEVELS.map((l: Shape) => [l.level, l.sign, l.pattern]),
    [
      [1, "circle", "circle sign"],
      [2, "square", "square sign"],
      [3, "diamond", "diamond sign"],
      [4, "double-diamond", "double diamond sign"],
    ],
  );
  const signs = mtbSigns(false) as { id: string; level: number | null; shape: string; color: string }[];
  assert.deepEqual(new Set(signs.map((s) => s.shape)).size, signs.length, "no two signs share a shape");
  assert.deepEqual(signs.at(-1), { id: mtbSignImageId(null), level: null, shape: "ring", color: MTB_TRAIL.color, outline: "#ffffff", scale: 1 });
  const strong = mtbSigns(true) as { id: string; color: string; scale: number }[];
  assert.deepEqual(strong.at(-1), { id: mtbSignImageId(null, true), level: null, shape: "ring", color: MTB_TRAIL.strongColor, outline: "#ffffff", scale: MTB_SIGN.strongScale }, "the switch's darker ring, as the legend's");
  for (const shape of MTB_LEVELS as Shape[]) assert.equal(signs.find((s) => s.level === shape.level)!.color, shape.color);
});

test("the layer: every white edge, then the unrated line and each level's, all solid, under every routable layer, from zoom 12", () => {
  for (const strong of [false, true]) {
    try {
      setAccessibility(strong, { remember: false });
      const layers = mtbTrailLayers("stress") as Layer[];
      assert.deepEqual(layers.map((l) => l.id), MTB_LINE_LAYER_IDS);
      const all = (stressOverlayLayers("stress") as Layer[]).map((l) => l.id);
      assert.deepEqual(all.slice(0, MTB_LINE_LAYER_IDS.length), MTB_LINE_LAYER_IDS, "every routable line draws over them");
      for (const shape of MTB_LEVELS as Shape[]) {
        const casing = layers.find((l) => l.id === mtbLevelCasingLayerId(shape.level))!;
        const line = layers.find((l) => l.id === mtbLevelLayerId(shape.level))!;
        assert.ok(layers.indexOf(casing) < layers.indexOf(line), "the edge under its line");
        assert.ok(layers.indexOf(casing) < layers.findIndex((l) => l.id === MTB_TRAIL_LAYER_ID), "every edge under every line");
        assert.equal(casing.minzoom, MTB_MIN_ZOOM);
        assert.equal(line.minzoom, MTB_MIN_ZOOM);
        const paint = mtbLevelPaint(shape.level, strong);
        assert.deepEqual(line.paint, paint.line);
        assert.deepEqual(casing.paint, { ...paint.casing, "line-color": mtbEdgeColor });
        assert.equal(line.paint["line-color"], shape.color);
        assert.ok(!("line-dasharray" in line.paint), "a solid line (v0.45.0: no dashes)");
        assert.equal(paint.casing["line-color"], MTB_HALO.color);
        assert.ok(!("line-dasharray" in casing.paint), "the shared solid white edge");
        const width = line.paint["line-width"] as number;
        assert.equal(width, strong ? MTB_LEVEL.strongWidth : MTB_LEVEL.width);
        assert.equal(casing.paint["line-width"], width + 2 * (strong ? MTB_HALO.strongPx : MTB_HALO.px));
        assert.ok(MTB_HALO.px >= 1.5 && MTB_HALO.strongPx > MTB_HALO.px, "1.5 px or more each side, wider with the switch");
        // Wide enough that the colour reads (the owner's report of 2026-10-12: 2 px did not), and as wide as the grey line.
        assert.ok(width >= 3, `${width} px`);
        assert.equal(width, strong ? MTB_TRAIL.strongWidth : MTB_TRAIL.width);
      }
    } finally {
      setAccessibility(false, { remember: false });
    }
  }
});

test("each level's layers draw only that level's mountain-bike trails; the grey line draws only the unrated ones; no routable layer draws any", () => {
  for (const mass of [false, true]) {
    for (const when of WHENS) {
      const filters = stressFilters(when, false, mass) as Record<string, unknown>;
      for (const id of MTB_LAYER_IDS) assert.ok(id in filters, id);
      const trail = { tier: 1, facility: "none", trail: true, unpaved: true, mtb: true, rpm: 80 };
      for (const shape of MTB_LEVELS as Shape[]) {
        for (const id of [mtbLevelLayerId(shape.level), mtbLevelCasingLayerId(shape.level)]) {
          for (const level of [1, 2, 3, 4]) assert.equal(draws(filters[id], id, { ...trail, mtb_level: level }), level === shape.level, `${id} and level ${level}`);
          assert.equal(draws(filters[id], id, trail), false, `${id}: an unrated trail is the grey line's`);
          assert.equal(draws(filters[id], id, { ...trail, mtb: false, mtb_level: shape.level }), false, `${id}: only the mountain-bike class`);
        }
      }
      assert.equal(draws(filters[MTB_TRAIL_LAYER_ID], MTB_TRAIL_LAYER_ID, trail), true, "an unrated trail is grey");
      for (const level of [1, 2, 3, 4]) assert.equal(draws(filters[MTB_TRAIL_LAYER_ID], MTB_TRAIL_LAYER_ID, { ...trail, mtb_level: level }), false, `the grey line leaves level ${level} to its layer`);
      for (const [id, filter] of Object.entries(filters)) {
        if (isMtbLayerId(id)) continue;
        for (const level of [1, 2, 3, 4]) assert.equal(draws(filter, id, { ...trail, mtb_level: level }), false, `${id} drew a level ${level} trail`);
      }
    }
  }
});

test("a level follows the ride time like the grey line, and a future MTB mode (`routableMtb`) moves the levels too", () => {
  const offpeak = stressFilters("weekday_offpeak", false, false) as Record<string, unknown>;
  const weekend = stressFilters("weekend", false, false) as Record<string, unknown>;
  const id = mtbLevelLayerId(2);
  assert.equal(draws(offpeak[id], id, { mtb: true, mtb_level: 2, car_free_only: ["weekend"] }), false);
  assert.equal(draws(weekend[id], id, { mtb: true, mtb_level: 2, car_free_only: ["weekend"] }), true);
  const routable = stressFilters("weekday_offpeak", false, false, true) as Record<string, unknown>;
  for (const layer of MTB_LAYER_IDS) assert.equal(draws(routable[layer], layer, { mtb: true, mtb_level: 2, tier: 1 }), false, layer);
});

// ---- 452a: "clearly unlike any routable trail or road"; v0.45.0: the trail signs mark it -------------------------

test("the signs: one symbol layer over the trails' lines, upright, spaced, giving way, from zoom 12, on every trail the lines draw", () => {
  for (const strong of [false, true]) {
    const [layer] = mtbSignLayers("stress", "weekday_offpeak", strong) as Symbol[];
    assert.equal(layer.id, MTB_SIGN_LAYER_ID);
    assert.equal(layer.type, "symbol");
    assert.equal(layer.minzoom, MTB_MIN_ZOOM);
    assert.equal(layer.layout["symbol-placement"], "line");
    assert.equal(layer.layout["icon-rotation-alignment"], "viewport", "upright whatever the line's bearing");
    assert.equal(layer.layout["icon-keep-upright"], false);
    assert.equal(layer.layout["icon-allow-overlap"], false, "signs give way to each other and to names");
    assert.deepEqual(layer.layout["symbol-spacing"], MTB_SIGN.spacing);
    const spacing = (zoom: number) => {
      const compiled = spec.expression.createExpression(MTB_SIGN.spacing as never, spec.latest.layout_symbol["symbol-spacing"] as never);
      assert.equal(compiled.result, "success");
      return Number((compiled.value as { evaluate: (g: unknown) => unknown }).evaluate({ zoom }));
    };
    assert.ok(spacing(12) >= 300, "not crowded zoomed out, where a trail comes in short tile pieces");
    assert.ok(spacing(16.5) < spacing(12), "closer zoomed in, so a trail in view has a sign");
    assert.equal(layer.layout["icon-padding"], MTB_SIGN.padding);
    assert.equal(layer.layout["icon-size"], undefined, "never scaled up: the switch's images are drawn larger");
    assert.ok(MTB_SIGN.strongScale > 1, "larger with the accessibility switch");
    // Each level's image, the ring for an unrated trail.
    const image = (properties: Record<string, unknown>) => {
      const compiled = spec.expression.createExpression(layer.layout["icon-image"] as never, spec.latest.layout_symbol["icon-image"] as never);
      assert.equal(compiled.result, "success");
      return String((compiled.value as { evaluate: (g: unknown, f: unknown) => unknown }).evaluate({ zoom: 15 }, { properties, type: 2 }));
    };
    for (const level of [1, 2, 3, 4]) assert.equal(image({ mtb: true, mtb_level: level }), mtbSignImageId(level, strong));
    assert.equal(image({ mtb: true }), mtbSignImageId(null, strong));
    // Yellow-edged on a trail shared with ATVs.
    for (const level of [1, 2, 3, 4]) assert.equal(image({ mtb: true, atv: true, mtb_level: level }), mtbSignImageId(level, strong, true));
    assert.equal(image({ mtb: true, atv: true }), mtbSignImageId(null, strong, true));
  }
  const all = (stressOverlayLayers("stress") as Layer[]).map((l) => l.id);
  for (const id of MTB_LINE_LAYER_IDS) assert.ok(all.indexOf(id) < all.indexOf(MTB_SIGN_LAYER_ID), `${id} under the signs`);
  assert.ok(all.indexOf(MTB_SIGN_LAYER_ID) < all.indexOf(MTB_LABEL_LAYER_ID), "a name wins a place over a sign");
  // The same trails as the lines: every mountain-bike trail, rated or not, never an ordinary trail, and at a level
  // (the Mountain Bike ride type, slice 6) only the harder ones, as the lines.
  const filters = stressFilters("weekday_offpeak", false, false) as Record<string, unknown>;
  for (const level of [undefined, 1, 2, 3, 4]) {
    assert.equal(draws(filters[MTB_SIGN_LAYER_ID], MTB_SIGN_LAYER_ID, { mtb: true, tier: 1, ...(level ? { mtb_level: level } : {}) }), true, `level ${level ?? "unrated"}`);
  }
  assert.equal(draws(filters[MTB_SIGN_LAYER_ID], MTB_SIGN_LAYER_ID, { tier: 1, trail: true }), false, "not an ordinary trail");
  const atTwo = stressFilters("weekday_offpeak", false, false, 2, true) as Record<string, unknown>;
  assert.equal(draws(atTwo[MTB_SIGN_LAYER_ID], MTB_SIGN_LAYER_ID, { mtb: true, mtb_level: 2 }), false);
  assert.equal(draws(atTwo[MTB_SIGN_LAYER_ID], MTB_SIGN_LAYER_ID, { mtb: true, mtb_level: 3 }), true);
  assert.equal(draws(atTwo[MTB_SIGN_LAYER_ID], MTB_SIGN_LAYER_ID, { mtb: true }), false, "an unrated trail counts as level 2");
});

test("no routable line is drawn with a sign, and no mountain-bike line is dashed or ticked any more", () => {
  for (const strong of [false, true]) {
    try {
      setAccessibility(strong, { remember: false });
      const layers = stressOverlayLayers("s") as Layer[];
      for (const layer of layers) {
        if (layer.type === "symbol" && (layer as unknown as Symbol).layout["icon-image"]) assert.ok([MTB_SIGN_LAYER_ID, MTB_AREA_LAYER_ID].includes(layer.id), `${layer.id} draws an icon`);
        if (isMtbLayerId(layer.id) && layer.type === "line") assert.ok(!("line-dasharray" in layer.paint), `${layer.id} is solid`);
      }
      assert.ok(!layers.some((l) => l.id === "mtb-trail-ticks"), "the ticks are gone");
      assert.ok(!("line-dasharray" in mtbTrailPaint(strong)));
    } finally {
      setAccessibility(false, { remember: false });
    }
  }
});

// ---- the trail names (the owner, 2026-10-10: "Also, for mountain bikes, try to make sure trail names are
// added in if they are available.") ----------------------------------------------------------------------

type Symbol = { id: string; type: string; minzoom?: number; filter: unknown; layout: Record<string, unknown>; paint: Record<string, unknown> };

/** The label colour MapLibre picks for a feature (the `match` on `mtb_level`). */
function labelColour(expression: unknown, properties: Record<string, unknown>): string {
  const compiled = spec.expression.createExpression(expression as never, spec.latest.paint_symbol["text-color"] as never, "layers[0].paint.text-color" as never);
  assert.equal(compiled.result, "success");
  const colour = (compiled.value as { evaluate: (g: unknown, f: unknown) => { toString(): string } }).evaluate({ zoom: 15 }, { properties, type: 2 });
  // The `match` hands back its output as written: a hex string.
  return String(colour).toLowerCase();
}

test("the names are drawn along the line on the mountain-bike layer only, from zoom 15, haloed, and thinned by collision", () => {
  const [label] = mtbLabelLayers("stress") as Symbol[];
  assert.equal(label.id, MTB_LABEL_LAYER_ID);
  assert.equal(label.type, "symbol");
  assert.equal(label.minzoom, MTB_LABEL_MIN_ZOOM);
  assert.equal(MTB_LABEL_MIN_ZOOM, 15);
  assert.equal(label.layout["symbol-placement"], "line");
  assert.deepEqual(label.layout["text-field"], ["get", "name"]);
  assert.deepEqual(label.layout["text-font"], ["Noto Sans Medium"], "a face the base map's glyphs carry (lib/railLayer.ts LABEL_FONT)");
  // Collision on (MapLibre's default), with room around each label and between repeats.
  assert.ok(!("text-allow-overlap" in label.layout) && !("text-ignore-placement" in label.layout));
  assert.ok((label.layout["text-padding"] as number) >= 4 && (label.layout["symbol-spacing"] as number) >= 250);
  // Curvy singletrack bends more than a road: MapLibre's default 45, not the 30 the Mass Ride labels use.
  assert.equal(label.layout["text-max-angle"], 45);
  // White, but under a light blaze (blazeLabels.test.ts).
  assert.equal((label.paint["text-halo-color"] as string[]).at(-1), "#ffffff");
  assert.ok((label.paint["text-halo-width"] as number) >= 1);
  assert.ok(isMtbLayerId(MTB_LABEL_LAYER_ID), "it follows the layer's switch");
  assert.ok(MTB_LAYER_IDS.includes(MTB_LABEL_LAYER_ID));
  const errors = spec.validateStyleMin({ version: 8, sources: { stress: { type: "vector", tiles: ["https://x/{z}/{x}/{y}"] } }, glyphs: "https://x/{fontstack}/{range}.pbf", layers: [label] } as never);
  assert.deepEqual(errors, []);
});

test("only named mountain-bike trails are labelled, rated or not, in every ride time and mode", () => {
  for (const mass of [false, true]) {
    for (const when of WHENS) {
      const filter = (stressFilters(when, false, mass) as Record<string, unknown>)[MTB_LABEL_LAYER_ID];
      const trail = { tier: 1, trail: true, mtb: true, rpm: 80 };
      assert.equal(draws(filter, MTB_LABEL_LAYER_ID, { ...trail, name: "Rosaryville Trail" }), true);
      assert.equal(draws(filter, MTB_LABEL_LAYER_ID, { ...trail, name: "Loop 3", mtb_level: 3 }), true);
      assert.equal(draws(filter, MTB_LABEL_LAYER_ID, trail), false, "no name, no label");
      assert.equal(draws(filter, MTB_LABEL_LAYER_ID, { tier: 1, trail: true, name: "Rock Creek Trail" }), false, "not a mountain-bike trail");
    }
  }
  const routable = stressFilters("weekday_offpeak", false, false, true) as Record<string, unknown>;
  assert.equal(draws(routable[MTB_LABEL_LAYER_ID], MTB_LABEL_LAYER_ID, { mtb: true, name: "X" }), false);
});

test("with no blaze, a name is in the street names' grey whatever its level, 4.5:1 or more on the white halo; the overview line keeps the level's colour", () => {
  // Not the level's colour: a blue (level 2) trail's name would read as a blue blaze (blazeLabels.test.ts).
  const expression = mtbLabelColor();
  for (const properties of [{}, ...(MTB_LEVELS as Shape[]).map((l) => ({ mtb_level: l.level }))]) {
    const colour = labelColour(expression, properties);
    assert.equal(colour, ROAD_LABEL.color);
    assert.ok(contrastRatio(colour, MTB_LABEL.halo) >= 4.5, `${contrastRatio(colour, MTB_LABEL.halo).toFixed(2)}:1`);
  }
  for (const strong of [false, true]) {
    const line = mtbOverviewPaint(strong)["line-color"];
    for (const shape of MTB_LEVELS as Shape[]) assert.equal(labelColour(line, { mtb_level: shape.level, blaze: "red" }), shape.color);
    assert.equal(labelColour(line, { blaze: "red" }), MTB_TRAIL.strongColor);
  }
  const [label] = mtbLabelLayers("stress", "weekday_offpeak", false) as Symbol[];
  assert.deepEqual(label.paint["text-color"], mtbLabelColor());
});
