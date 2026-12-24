// OWNER-DECISIONS 375 (2026-10-04): zoomed out Columbia's pathways merged into blobs, so the lines and rails were
// thinned at z10 and z11, but not the edge, and the color was a hairline in it. Since 2026-12-24 (the owner's yes to
// the map look audit) the color has more of the line and the widths grow smoothly to z14, with no jump at z12; so the
// old steps this file held are gone on purpose. With the accessibility switch nothing is thinner than it was.
import { test } from "node:test";
import assert from "node:assert/strict";
import { STRESS_ZOOMS } from "./lib/mapStyle.ts";
import {
  CASING_EXTRA_PX,
  FACILITIES,
  FULL_WIDTH_MIN_ZOOM,
  PALETTES,
  UNPAVED_PALETTES,
  GRAVEL_PALETTES,
  UNKNOWN_SURFACE_DASH,
  ZOOMED_OUT_MIN_PX,
  ZOOMED_OUT_NEAR_ZOOM,
  ZOOMED_OUT_WIDTHS,
  facilityLayers,
  facilityWidthAt,
  gapLayers,
  railWidth,
  stressCasingLayers,
  stressLayers,
  tiersFor,
  unknownSurfaceLayers,
  unpavedLayers,
  unpavedWidth,
} from "./stressStyle.js";
import { paintAt } from "./testSupport/paintAt.ts";

type Tier = ReturnType<typeof tiersFor>[number];
type Layer = { id: string; paint: Record<string, unknown> };
type Facility = (typeof FACILITIES)[number];

const ZOOMS = [7, 8, 9, 9.5, 9.9, 10, 10.5, 11, 11.2, 11.5, 11.95, 12, 12.05, 12.5, 13, 13.5, 13.95, 14, 15, 16];
const tiers = (strong = false) => tiersFor("twotone", strong) as Tier[];
const num = (layer: Layer, name: string, props: Record<string, unknown>, zoom: number) => paintAt(layer, name, props, zoom) as number;
const lineOf = (layers: unknown, tier: number) => (layers as Layer[]).find((l) => l.id.endsWith(`-${tier}`)) as Layer;
const rails = (all: Tier[], facility: Facility): Layer => ({ id: "rails", paint: { "line-width": facilityWidthAt(facility, undefined, all) } });
const near = (a: number, b: number, why: string) => assert.ok(Math.abs(a - b) < 1e-9, `${why}: ${a}, not ${b}`);

/** What a rider sees of a calm tier at a zoom: the color, the dark edge a side, the rail a side, the whole line. */
function seen(strong: boolean, zoom: number, facility: Facility | null = FACILITIES[0], tier = 1) {
  const all = tiers(strong);
  const props = { tier, facility: facility?.facility ?? "none" };
  const line = num(lineOf(stressLayers("s", undefined, all), tier), "line-width", props, zoom);
  const casing = num(lineOf(stressCasingLayers("s", undefined, all), tier), "line-width", props, zoom);
  const whole = facility ? num(rails(all, facility), "line-width", props, zoom) : casing;
  return { line, edge: (casing - line) / 2, rail: (whole - casing) / 2, whole };
}

/** What was drawn before 2026-12-24: steps at z10, z11 and z12. */
function before(strong: boolean, zoom: number, facility: Facility | null = FACILITIES[0], tier = 1) {
  const t = tiers(strong)[tier - 1];
  const [line, rail] = zoom < 11 ? [0.55, 0.4] : zoom < 12 ? [0.75, 0.6] : [1, 1];
  return { line: t.width * line, edge: (t.casingExtra ?? CASING_EXTRA_PX) / 2, rail: facility ? Math.max(1, railWidth(facility, strong) * rail) : 0 };
}

test("the zooms are the server's and the style's: the table runs from the widest zoom to the closest", () => {
  assert.equal(FULL_WIDTH_MIN_ZOOM, STRESS_ZOOMS.quiet);
  assert.equal(ZOOMED_OUT_NEAR_ZOOM, 11, "core.stress_tiles.TRAILS_NEAR_MIN_ZOOM, which tests/test_stress_tiles.py holds");
  assert.deepEqual(ZOOMED_OUT_WIDTHS.map(([zoom]) => zoom), [7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]);
  assert.equal(ZOOMED_OUT_WIDTHS[0][0], STRESS_ZOOMS.min);
});

test("a paved path by zoom: the color, its edge and its rail", () => {
  for (const [zoom, line, edge, rail, whole] of [
    [7, 1.75, 0.5, 0.5, 3.75],
    [10, 2, 0.5, 1, 5],
    [11, 2.25, 0.5, 1.25, 5.75],
    [12, 2.5, 0.5, 1.5, 6.5],
    [13, 2.5, 0.75, 2, 8],
    [14, 2.5, 1, 2.5, 9.5],
    [15, 2.5, 1, 2.5, 9.5],
    [16, 3.125, 1.25, 3.125, 11.875],
    [17, 3.75, 1.5, 3.75, 14.25],
    [18, 4.5, 1.8, 4.5, 17.1],
  ]) {
    const now = seen(false, zoom);
    near(now.line, line, `z${zoom} line`);
    near(now.edge, edge, `z${zoom} edge`);
    near(now.rail, rail, `z${zoom} rail`);
    near(now.whole, whole, `z${zoom} whole`);
  }
});

for (const strong of [false, true]) {
  test(`${strong ? "with" : "without"} the accessibility switch the color is never thinner than it was, and at z14 and z15 all is as it was`, () => {
    for (const tier of [1, 2]) {
      for (const facility of [...FACILITIES, null]) {
        for (const zoom of ZOOMS) {
          const [now, was] = [seen(strong, zoom, facility, tier), before(strong, zoom, facility, tier)];
          const at = `LTS ${tier} ${facility?.facility ?? "none"} z${zoom}`;
          assert.ok(now.line >= was.line - 1e-9, `${at}: ${now.line} < ${was.line}`);
          if (zoom < 14 || zoom > 15) continue;
          for (const part of ["line", "edge", "rail"] as const) near(now[part], was[part], `${at} ${part}`);
        }
      }
    }
  });

  test(`${strong ? "with" : "without"} the switch no width jumps at a zoom, z12 or any other`, () => {
    for (const facility of [...FACILITIES, null]) {
      for (const zoom of [8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]) {
        const [a, b] = [seen(strong, zoom - 0.01, facility), seen(strong, zoom, facility)];
        // A whole zoom adds 4.3 px at most (the switch's protected lane from z11 to z12), so a hundredth of one hardly any.
        assert.ok(b.whole >= a.whole - 1e-9 && b.whole - a.whole < 0.05, `${facility?.facility} z${zoom}: ${a.whole} to ${b.whole}`);
      }
    }
  });
}

test("low vision: with the switch the edge and every rail are never thinner than they were, at any zoom or tier", () => {
  for (const facility of FACILITIES) {
    for (const zoom of ZOOMS) {
      for (const tier of [1, 2]) {
        const [now, was] = [seen(true, zoom, facility, tier), before(true, zoom, facility, tier)];
        near(now.edge, was.edge * (zoom === 16 ? 1.25 : 1), `${facility.facility} z${zoom} edge`);
        assert.ok(now.rail >= was.rail - 1e-9, `${facility.facility} z${zoom}: rail ${now.rail} < ${was.rail}`);
        assert.ok(now.whole > seen(false, zoom, facility, tier).whole, `${facility.facility} z${zoom}: wider than without the switch`);
      }
    }
  }
});

test("every line keeps a pixel a side of edge or solid rail, each 3:1 on the ground, at every zoom", () => {
  for (const zoom of ZOOMS) {
    for (const tier of [1, 2]) {
      for (const facility of [...FACILITIES, null]) {
        const { edge, rail } = seen(false, zoom, facility, tier);
        // Only a path's rail is solid; the others' gaps leave the edge alone against the ground.
        const solid = facility?.facility === "path" ? edge + rail : edge;
        assert.ok(solid >= 1 - 1e-9, `${facility?.facility ?? "none"} LTS ${tier} z${zoom}: ${solid} px`);
      }
    }
  }
});

test("only a way that has a path's rails has the slim edge: an unnamed gravel trail and a trail of unknown surface keep theirs", () => {
  const casing = lineOf(stressCasingLayers("s", undefined, tiers()), 1);
  const edge = (props: Record<string, unknown>, layer = casing) => (num(layer, "line-width", { tier: 1, ...props }, 11) - 2.25) / 2;
  const trail = { facility: "path", trail: true };
  near(edge({ ...trail, unpaved: false }), 0.5, "paved");
  near(edge({ ...trail, unpaved: true, trail_name: "C&O Canal Towpath" }), 0.5, "named gravel");
  near(edge({ ...trail, unpaved: true }), 1, "unnamed gravel");
  near(edge(trail), 1, "unknown surface");
  near(edge(trail, (unknownSurfaceLayers("s", undefined, tiers()) as Layer[])[0]), 1, "unknown surface's own edge");
  // A road closed to cars at the ride time shown has a path's rails, so its edge too; at another time neither.
  const weekend = lineOf(stressCasingLayers("s", "weekend", tiers()), 1);
  near(edge({ facility: "none", car_free: "weekend" }, weekend), 0.5, "closed to cars now");
  near(edge({ facility: "none", car_free: "weekend" }), 1, "open to cars now");
});

test("rails on busy streets are slimmed and smooth as the calm ones are, and as they were from z14", () => {
  for (const strong of [false, true]) {
    const all = tiers(strong);
    for (const facility of FACILITIES) {
      for (const tier of all.filter((t) => t.tier >= 3)) {
        const whole = (zoom: number) => num(rails(all, facility), "line-width", { tier: tier.tier, facility: facility.facility }, zoom);
        const full = tier.width + tier.casingExtra + 2 * railWidth(facility, strong);
        near(whole(14), full, `${tier.short} ${facility.facility} z14`);
        if (strong) near(whole(12), full, `${tier.short} ${facility.facility} z12, with the switch`);
        else if (facility.facility !== "lane") assert.ok(whole(12) < whole(13) && whole(13) < full);
        assert.ok(whole(12) - whole(11.99) < 0.06, `${tier.short} ${facility.facility}: no jump at z12`);
      }
    }
  }
});

test("the surface-unknown edge's dashes fall where its line's do, at every whole zoom", () => {
  // MapLibre measures a dash in the line's width at the whole zoom below.
  for (const strong of [false, true]) {
    const [edge, line] = unknownSurfaceLayers("s", undefined, tiers(strong)) as Layer[];
    for (const zoom of [7, 8, 9, 10, 11, 12, 13, 14, 16]) {
      const dash = (layer: Layer) => (layer.id === "stress-unknown" ? UNKNOWN_SURFACE_DASH : (paintAt(layer, "line-dasharray", {}, zoom) as number[]));
      const px = (layer: Layer) => dash(layer).map((d) => d * num(layer, "line-width", { tier: 1, trail: true }, zoom));
      px(edge).forEach((d, i) => near(d, px(line)[i], `strong=${strong} z${zoom}`));
    }
  }
});

test("the colours are the same zoomed out: the two-tone line and casing, and the brown unpaved ramp", () => {
  const all = tiers();
  for (const tier of all.filter((t) => t.tier < 3)) {
    for (const [unpaved, rough] of [[false, false], [true, false], [true, true]]) {
      const props = { tier: tier.tier, unpaved, rough };
      for (const maker of [stressLayers, stressCasingLayers]) {
        const layer = lineOf(maker("s", undefined, all), tier.tier);
        const at = (z: number) => paintAt(layer, "line-color", props, z);
        assert.equal(at(10), at(14), `${tier.short} ${maker.name} unpaved=${unpaved}`);
        assert.equal(at(11), at(14));
      }
    }
    const line = lineOf(stressLayers("s", undefined, all), tier.tier);
    const key = tier.tier as 1 | 2;
    assert.equal(paintAt(line, "line-color", { tier: tier.tier, unpaved: false }, 10), PALETTES.twotone[key].color);
    assert.equal(paintAt(line, "line-color", { tier: tier.tier, unpaved: true, rough: true }, 10), UNPAVED_PALETTES.twotone[key].color);
    assert.equal(paintAt(line, "line-color", { tier: tier.tier, unpaved: true }, 10), GRAVEL_PALETTES.twotone[key].color);
  }
});

test("the unpaved mark is three fifths of its thinned line, a pixel at least, never wider than from z12; LTS 2's gap is its line", () => {
  for (const strong of [false, true]) {
    const all = tiers(strong);
    for (const zoom of ZOOMS) {
      const line2 = num(lineOf(stressLayers("s", undefined, all), 2), "line-width", { tier: 2 }, zoom);
      near(num(lineOf(gapLayers("s", undefined, all), 2), "line-width", { tier: 2 }, zoom), line2, "the gap is drawn at the line's width");
      for (const tier of all.filter((t) => t.tier < 3)) {
        const width = (z: number) => num(lineOf(unpavedLayers("s", undefined, all), tier.tier), "line-width", { tier: tier.tier, unpaved: true }, z);
        const own = num(lineOf(stressLayers("s", undefined, all), tier.tier), "line-width", { tier: tier.tier }, zoom);
        const at = `${tier.short} z${zoom} strong=${strong}`;
        if (Number.isInteger(zoom)) near(width(zoom), Math.min(unpavedWidth(tier) * (zoom === 16 ? 1.25 : 1), Math.max(ZOOMED_OUT_MIN_PX, own * 0.6)), at);
        assert.ok(width(zoom) >= 1 && width(zoom) < own, `${at}: the mark ${width(zoom)} stays inside the line ${own}`);
        assert.ok(width(zoom) <= width(zoom + 1) + 1e-9, `${at}: the mark does not shrink as the map zooms in`);
      }
    }
  }
});

test("the busy roads' own lines, which the tiles do not carry zoomed out, are left as they were", () => {
  const all = tiers();
  for (const tier of all.filter((t) => t.tier >= 3)) {
    const line = lineOf(stressLayers("s", undefined, all), tier.tier);
    assert.equal(num(line, "line-width", { tier: tier.tier }, 10), num(line, "line-width", { tier: tier.tier }, 12));
  }
});

test("every rail layer carries the smooth widths, in the layers the map is given", () => {
  for (const layer of [...facilityLayers("s"), ...facilityLayers("s", undefined, undefined, true)]) {
    const width = layer.paint["line-width"] as unknown[];
    assert.deepEqual(width.slice(0, 3), ["interpolate", ["linear"], ["zoom"]]);
  }
});
