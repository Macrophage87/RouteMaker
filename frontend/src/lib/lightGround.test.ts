// The light map's quieter ground and region edge (lib/lightGround.ts, lib/mapGlue.ts coverageMaskLayers; Stephen,
// 2026-12-24), plain and with the accessibility switch. The colors drawn on it are held to 3:1 by the tests that read
// testSupport/lightColours.ts (stressContrast, mtbTrail, unpavedBrown, gravelGrey, defaultPalette, stationIcons).
import { test } from "node:test";
import assert from "node:assert/strict";
import { namedFlavor } from "@protomaps/basemaps";
import { contrastRatio, setAccessibility, setDarkMap, tiersFor } from "../stressStyle.js";
import { VISIONS, deltaE2000, simulate } from "../testSupport/colourVision.ts";
import { baseSurfaces } from "../testSupport/baseSurfaces.ts";
import { lightColours } from "./lightGround.ts";
import { basemapLayers, repaintLightGround } from "./mapFlavour.ts";
import { coverageMaskLayers } from "./mapGlue.ts";
import { ROUTE_BLUE, ROUTE_CASING_CVD } from "./routeColours.ts";
import { TOPO_COLOURS } from "./topoLines.ts";
import { RESTRICTED_EDGE_LAYER, RESTRICTED_TINT_LAYER, restrictedLayers } from "./restrictedSites.ts";

type Painted = { id: string; paint: Record<string, unknown> };

function over(top: string, alpha: number, under: string): string {
  const at = (hex: string, i: number) => parseInt(hex.slice(1 + 2 * i, 3 + 2 * i), 16);
  return `#${[0, 1, 2].map((i) => Math.round(at(top, i) * alpha + at(under, i) * (1 - alpha)).toString(16).padStart(2, "0")).join("")}`;
}

test("the base map draws the ground, and its background is the earth, so there is no second edge past the archive", () => {
  for (const strong of [false, true]) {
    const colours = lightColours(strong);
    const paint = (id: string) => (basemapLayers("light", strong) as Painted[]).find((l) => l.id === id)!.paint;
    assert.equal(paint("water")["fill-color"], colours.water);
    assert.equal(paint("water_river")["line-color"], colours.water);
    assert.equal(paint("background")["background-color"], colours.earth);
    for (const fill of [colours.park_b, colours.wood_b, colours.scrub_b, colours.zoo]) assert.ok(JSON.stringify(paint("landuse_park")).includes(fill), fill);
  }
});

// The build of 2026-12-24: the first quiet park put LTS 1.5 at 5.2 for a deuteranope (7.9 on Protomaps' park).
test("the calm levels are 10 CIEDE2000 or more off parks, woods, grass and water, or no nearer than on Protomaps', in every color vision", () => {
  const before = namedFlavor("light");
  for (const strong of [false, true]) {
    const colours = lightColours(strong);
    const tiers = tiersFor(strong ? "cvd" : "twotone", strong);
    const fills = [tiers[0].color, tiers[0].half?.color, tiers[1].color].filter(Boolean) as string[];
    for (const key of ["park_b", "wood_b", "scrub_b", "water"] as const) {
      for (const fill of fills) {
        for (const vision of VISIONS) {
          const off = (ground: string) => deltaE2000(simulate(fill, vision), simulate(ground, vision));
          // LTS 1 on the default woods is 9.6 for a protanope: any greener and LTS 1.5 is under 9.6 for a deuteranope.
          const least = key === "wood_b" && !strong ? 9.5 : 10;
          assert.ok(off(colours[key]) >= Math.min(least, off(before[key])) - 0.05, `${fill} on ${key} ${colours[key]}, ${vision}: ${off(colours[key])}`);
        }
      }
    }
  }
});

test("parks and water stand off the land as Protomaps' do or more, and with the accessibility switch woods and grass too", () => {
  const before = namedFlavor("light");
  for (const strong of [false, true]) {
    const colours = lightColours(strong);
    for (const key of strong ? (["park_b", "water", "wood_b", "scrub_b"] as const) : (["park_b", "water"] as const)) {
      assert.ok(contrastRatio(colours[key], colours.earth) >= contrastRatio(before[key], before.earth), `${key} ${strong}`);
    }
  }
});

test("LTS 1 stands off the water better than off Protomaps' in the color vision that tells them apart least, its dark edge 4:1 or more there", () => {
  const water = lightColours(true).water;
  const least = (line: string, ground: string) => Math.min(...VISIONS.map((v) => deltaE2000(simulate(line, v), simulate(ground, v))));
  const calm = tiersFor("cvd", true)[0];
  assert.ok(least(calm.color, water) > least(calm.color, namedFlavor("light").water) + 3);
  for (const palette of ["twotone", "cvd"]) for (const strong of [false, true]) assert.ok(contrastRatio(tiersFor(palette, strong)[0].casing, lightColours(strong).water) >= 4, palette);
});

test("the route, the index contours, and a closed or wilderness area's edge on its own tint are 3:1 or more on every ground", () => {
  const layers = restrictedLayers(false, "") as Painted[];
  const at = (id: string, name: string) => layers.find((l) => l.id === id)!.paint[name] as unknown[];
  const [, , , gatedTint, siteTint] = at(RESTRICTED_TINT_LAYER, "fill-color") as string[];
  const [, , , gatedAlpha, siteAlpha] = at(RESTRICTED_TINT_LAYER, "fill-opacity") as number[];
  const [, , , gatedEdge, siteEdge] = at(RESTRICTED_EDGE_LAYER, "line-color") as string[];
  for (const [name, ground] of Object.entries(baseSurfaces())) {
    for (const colour of [ROUTE_BLUE, ROUTE_CASING_CVD, TOPO_COLOURS.index]) assert.ok(contrastRatio(colour, ground) >= 3, `${colour} on ${name}`);
    assert.ok(contrastRatio(gatedEdge, over(gatedTint, gatedAlpha, ground)) >= 3, `wilderness on ${name}`);
    assert.ok(contrastRatio(siteEdge, over(siteTint, siteAlpha, ground)) >= 3, `closed on ${name}`);
  }
});

test("the region's edge is 3:1 or more on both its sides over every ground, and no lighter or thinner with the accessibility switch", () => {
  for (const strong of [false, true]) {
    const [mask, edge] = coverageMaskLayers(strong).map((l) => l.paint);
    for (const [name, ground] of Object.entries(baseSurfaces())) {
      const outside = over(mask["fill-color"] as string, mask["fill-opacity"] as number, ground);
      for (const side of [ground, outside]) assert.ok(contrastRatio(edge["line-color"] as string, side) >= 3, `${name} ${side}`);
    }
  }
  assert.deepEqual(coverageMaskLayers(true).map((l) => l.paint), [
    { "fill-color": "#5b616b", "fill-opacity": 0.42 },
    { "line-color": "#2f343b", "line-width": 1.5 },
  ]);
});

test("the switch repaints the light map's ground and edge in place, and leaves the dark map's alone", () => {
  const painted = new Map<string, unknown>();
  const map = { getLayer: () => ({}), setPaintProperty: (id: string, name: string, value: unknown) => void painted.set(`${id}|${name}`, value) };
  try {
    for (const strong of [true, false]) {
      setAccessibility(strong);
      repaintLightGround(map);
      assert.ok(JSON.stringify(painted.get("landuse_park|fill-color")).includes(lightColours(strong).wood_b));
      assert.equal(painted.get("coverage-edge|line-width"), strong ? 1.5 : 1);
      assert.equal(painted.get("coverage-sea|fill-color"), lightColours(strong).water);
    }
    setDarkMap(true);
    painted.clear();
    repaintLightGround(map);
    assert.equal(painted.size, 0);
  } finally {
    setDarkMap(false);
    setAccessibility(false);
  }
});
