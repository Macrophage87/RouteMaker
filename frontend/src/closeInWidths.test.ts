// The owner's yes to the map look audit (2026-12-24): lines grow from z15 as the ground does, so a street is no thread
// where the rider looks closest, and calm dead ends are slim at z14 and z15.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  BUSY_MIN_TIER,
  DARK_MAP,
  FACILITIES,
  FAINT,
  PALETTES,
  closeIn,
  contrastRatio,
  facilityWidthAt,
  faintEdgeColour,
  gapLayers,
  halfRingLayers,
  halfStepLayers,
  ringLayers,
  stressCasingLayers,
  stressLayers,
  tiersFor,
  unpavedLayers,
} from "./stressStyle.js";
import { ROUTE_BAND_WIDTH, ROUTE_CORRIDOR_CASING_WIDTH } from "./lib/routeColours.ts";
import { outerAt, paintAt } from "./testSupport/paintAt.ts";

type Tier = ReturnType<typeof tiersFor>[number];
type Layer = { id: string; paint: Record<string, unknown> };

const GROWN = [[14, 1], [15, 1], [15.5, 1.125], [16, 1.25], [17, 1.5], [18, 1.8], [19, 1.8]];
const LOOKS = Object.keys(PALETTES).flatMap((palette) => [false, true].flatMap((strong) => [false, true].map((dark) => ({ palette, strong, dark }))));
const near = (a: number, b: number, why: string) => assert.ok(Math.abs(a - b) < 1e-9, `${why}: ${a}, not ${b}`);
const all = (makers: Array<(source: string, when: undefined, tiers: Tier[]) => unknown>, tiers: Tier[]) => makers.flatMap((make) => make("s", undefined, tiers) as Layer[]);
const tierOf = (layer: Layer) => Number(layer.id.at(-1));

test("line, edge, gap, ring, half step, unpaved mark and rail grow together from z15: x1.25 at z16, x1.5 at z17, x1.8 at z18", () => {
  for (const { palette, strong } of LOOKS.filter((l) => !l.dark)) {
    const tiers = tiersFor(palette, strong) as Tier[];
    const layers = all([stressLayers, stressCasingLayers, gapLayers, ringLayers, halfRingLayers, halfStepLayers, unpavedLayers], tiers);
    for (const f of FACILITIES) for (const t of tiers) layers.push({ id: `rail-${f.facility}-${t.tier}`, paint: { "line-width": facilityWidthAt(f, undefined, tiers) } });
    for (const layer of layers) {
      for (const [zoom, grown] of GROWN) {
        const props = { tier: tierOf(layer), facility: "none" };
        near(outerAt(layer, props, zoom), outerAt(layer, props, 15) * grown, `${palette} strong=${strong} ${layer.id} z${zoom}`);
      }
    }
  }
});

test("a busy road's edge meets its line at every zoom, and its gap layer fills it in the edge's color, so no ground shows in its dashes", () => {
  for (const { palette, strong, dark } of LOOKS) {
    const tiers = tiersFor(palette, strong, dark) as Tier[];
    for (const tier of tiers.filter((t) => t.tier >= BUSY_MIN_TIER)) {
      const own = (layers: unknown) => (layers as Layer[]).find((l) => tierOf(l) === tier.tier) as Layer;
      const [line, casing, gap] = [stressLayers, stressCasingLayers, gapLayers].map((make) => own(make("s", undefined, tiers)));
      for (const zoom of [13, 13.5, 14, 14.5, 15, 16, 16.5, 17, 18]) {
        const props = { tier: tier.tier };
        const width = paintAt(line, "line-width", props, zoom) as number;
        assert.ok((paintAt(casing, "line-gap-width", props, zoom) as number) <= width + 1e-9, `${palette} ${tier.short} z${zoom}`);
        if (zoom < 14) continue;
        near(paintAt(gap, "line-width", props, zoom) as number, width, `${palette} ${tier.short} gap z${zoom}`);
        assert.equal(paintAt(gap, "line-opacity", props, zoom), 1);
        for (const road of [props, { ...props, unpaved: true, rough: true }, { ...props, unpaved: true }]) assert.equal(paintAt(gap, "line-color", road, zoom), paintAt(casing, "line-color", road, zoom));
      }
    }
  }
});

test("the route stays wider than any street under it, at every zoom", () => {
  const casing = { id: "route-casing", paint: { "line-width": closeIn(ROUTE_CORRIDOR_CASING_WIDTH) } };
  for (const strong of [false, true]) {
    const tiers = tiersFor("twotone", strong) as Tier[];
    for (const zoom of [14, 15, 16, 17, 18]) {
      const route = paintAt(casing, "line-width", {}, zoom) as number;
      for (const f of FACILITIES) {
        for (const tier of tiers) {
          const street = paintAt({ id: "rail", paint: { "line-width": facilityWidthAt(f, undefined, tiers) } }, "line-width", { tier: tier.tier }, zoom) as number;
          assert.ok(route >= street + 3, `${tier.short} ${f.facility} z${zoom} strong=${strong}: route ${route}, street ${street}`);
        }
      }
    }
  }
  assert.ok(ROUTE_BAND_WIDTH < ROUTE_CORRIDOR_CASING_WIDTH);
});

const DEAD = { facility: "none", overview: 3 };
const LIGHT_GROUNDS = ["#e2dfda", "#ffffff", "#b0d3a5"];
const DARK_GROUNDS = [DARK_MAP.topSurface, "#2e2f32", "#263832"];

test("a calm dead end is slim and soft at z14 and z15 with no half step's color, whole from z16; its edge is not faded", () => {
  const tiers = tiersFor("twotone") as Tier[];
  for (const tier of tiers.slice(0, 2)) {
    const own = (layers: unknown) => (layers as Layer[]).filter((l) => tierOf(l) === tier.tier);
    const [line] = own(stressLayers("s", undefined, tiers));
    const [casing] = own(stressCasingLayers("s", undefined, tiers));
    const halves = own(halfStepLayers("s", undefined, tiers));
    const dead = { ...DEAD, tier: tier.tier, half: true };
    for (const zoom of [14, 15]) {
      near(paintAt(line, "line-width", dead, zoom) as number, tier.width * 0.6, `${tier.short} z${zoom}`);
      near(outerAt(casing, dead, zoom), tier.width * 0.6 + 2, `${tier.short} edge z${zoom}`);
      assert.equal(paintAt(line, "line-opacity", dead, zoom), 0.6);
      assert.equal(paintAt(casing, "line-opacity", dead, zoom), 1, "the edge keeps its contrast");
      for (const half of halves) assert.equal(paintAt(half, "line-opacity", dead, zoom), 0, half.id);
    }
    for (const layer of [line, casing, ...halves]) for (const name of ["line-width", "line-opacity"]) assert.equal(paintAt(layer, name, dead, 16), paintAt(layer, name, { tier: tier.tier }, 16), `${layer.id} ${name} z16`);
    // A way a rider looks for, or one on no dead end, is as it was.
    for (const other of [{}, { ...DEAD, facility: "lane" }, { ...DEAD, facility: "path" }, { ...DEAD, trail_name: "Capital Crescent Trail" }, { ...DEAD, popular: 1 }, { ...DEAD, car_free: "weekend" }, { overview: 1 }, { overview: 2 }]) {
      assert.equal(paintAt(line, "line-opacity", { tier: tier.tier, ...other }, 15), 1, JSON.stringify(other));
      assert.equal(paintAt(line, "line-width", { tier: tier.tier, ...other }, 15), tier.width, JSON.stringify(other));
    }
  }
});

test("low vision: a dead end's line or edge is still 3:1 on every ground, light and dark; with the switch it is as it was", () => {
  for (const [dark, grounds] of [[false, LIGHT_GROUNDS], [true, DARK_GROUNDS]] as const) {
    for (const palette of Object.keys(PALETTES)) {
      for (const tier of (tiersFor(palette, false, dark) as Tier[]).slice(0, 2)) {
        // The soft line over what lies under it: LTS 2's gap line, else its edge.
        const under = tier.dash ? tier.gap! : tier.casing;
        const mixed = `#${[1, 3, 5].map((i) => Math.round(0.6 * parseInt(tier.color.slice(i, i + 2), 16) + 0.4 * parseInt(under.slice(i, i + 2), 16)).toString(16).padStart(2, "0")).join("")}`;
        for (const ground of grounds) assert.ok(Math.max(contrastRatio(mixed, ground), contrastRatio(tier.casing, ground)) >= 3, `${palette} ${tier.short} dark=${dark} on ${ground}`);
      }
    }
  }
  const strong = tiersFor("cvd", true) as Tier[];
  for (const layer of all([stressLayers, stressCasingLayers, halfStepLayers], strong)) {
    if (tierOf(layer) >= BUSY_MIN_TIER) continue;
    for (const name of ["line-width", "line-opacity"]) assert.equal(paintAt(layer, name, { ...DEAD, tier: tierOf(layer) }, 15), paintAt(layer, name, { tier: tierOf(layer) }, 15), `${layer.id} ${name}`);
  }
});

test("a faint busy road's edge on the dark map is 3:1 on every surface: the light grey, not LTS 4's pale red", () => {
  for (const tier of tiersFor("twotone", false, true) as Tier[]) {
    assert.equal(faintEdgeColour(tier), DARK_MAP.edge);
    for (const ground of DARK_GROUNDS) {
      const seen = `#${[1, 3, 5].map((i) => Math.round(FAINT.edgeOpacity * parseInt(DARK_MAP.edge.slice(i, i + 2), 16) + (1 - FAINT.edgeOpacity) * parseInt(ground.slice(i, i + 2), 16)).toString(16).padStart(2, "0")).join("")}`;
      assert.ok(contrastRatio(seen, ground) >= 3, `${ground}: ${contrastRatio(seen, ground).toFixed(2)}`);
    }
  }
});
