// The dark base map (lib/mapFlavour.ts; the owner, 2026-11-01: battery audit): every overlay colour that meets the
// map, held to WCAG 1.4.11's 3:1 on the dark flavour's own surfaces, as stressContrast.test.ts holds them on the
// light one; the dark-map variants change nothing on the light map; and the switch keeps the overlay.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { layers as protomapsLayers, namedFlavor } from "@protomaps/basemaps";
import {
  DARK_MAP,
  DEFAULT_PALETTE,
  FAINT,
  MTB_HALO,
  MTB_LEVELS,
  MTB_SIGN,
  MTB_TRAIL,
  PALETTES,
  FACILITIES,
  OTHER_LABEL,
  OTHER_LABEL_LAYER_IDS,
  PLACE_LABEL,
  PLACE_LABEL_LAYER_IDS,
  ROAD_LABEL,
  ROAD_LABEL_LAYER_IDS,
  placeLabelPaint,
  roadLabelPaint,
  trailLabelPaint,
  contrastRatio,
  currentTiers,
  darkMapOn,
  faintEdgeColour,
  relativeLuminance,
  setDarkMap,
  styleKey,
  subscribePalette,
  tiersFor,
  facilityLayers,
} from "./stressStyle.js";
import { setStressPalette } from "./lib/mapGlue.ts";
import { ROUTE_BLUE, ROUTE_BLUE_DARK_MAP, ROUTE_CASING_CVD, ROUTE_CASING_CVD_DARK_MAP, casingOnMap, routePaint } from "./lib/routeColours.ts";
import { baseSurfaces } from "./testSupport/baseSurfaces.ts";
import { WAY_COLORS, WAY_COLORS_DARK } from "./lib/longTrips.ts";
import { VISIONS, closestPair } from "./testSupport/colourVision.ts";
import { DARK_PAINT, GHOST_LAYER, GHOST_PAINT, MASK_DARK, MASK_EDGE_DARK, SCENIC_DARK_COLOUR, applyDarkPaint, withDarkPaint } from "./lib/darkPaint.ts";
import { MAP_DARK_CLASS, applyMapFlavour, basemapLayers, basemapPaintChanges, flavourColours, isDark, mapFlavourFor, nextLightChange, overlayDarkPaint, overlayLightPaint, spriteFor } from "./lib/mapFlavour.ts";
import { coverageMaskLayers } from "./lib/mapGlue.ts";
import { DC_MASK_LAYERS } from "./lib/dcBoundary.ts";
import { SCENIC_CASING_LAYER, SCENIC_COLOUR, scenicCasingLayer, scenicPointLayers } from "./lib/scenicLayer.ts";
import { OUTLINE, OUTLINE_DARK_MAP, stationIcon } from "./lib/stationIcons.ts";
import { ALERT, ALERTS_LAYER, ALERT_RING_DARK_MAP, HOLE, LEADER_LINE_DARK_MAP, LEADER_RING, LEADER_ROUTE_LAYER, ROLE_COLOURS, TRAIL_LAYER, TRAIL_OPACITY, TRAIL_OPACITY_DARK_MAP, alertStroke, dotImage, dotsLayers, setRideDotsFlavour } from "./lib/rideDotsLayer.ts";
import { CHOICE_CASING_LAYER, CHOICE_CASING_OPACITY, CHOICE_DIRECT, CHOICE_LINE_OPACITY, CHOICE_OTHER, CHOICE_TRAILMAXXED } from "./lib/routeChoice.ts";
import { CLOSED_RED, LANE_AMBER } from "./lib/closureMap.ts";
import { CLOSED_RING, CLOSED_RING_DARK_MAP, closedStationIcon } from "./lib/stationIcons.ts";
import { RAIL_LAYERS, STATION_NAME, railLayers, setRailFlavour, stationNamePaint } from "./lib/railLayer.ts";
import { closedIconId } from "./lib/railStations.ts";
import { TOPO_COLOURS, TOPO_DARK_COLOURS, topoLayers } from "./lib/topoLines.ts";
import { bothSprites, setCorridorStyle, styleExtraUrls } from "./lib/corridorStore.ts";
import { CLIMB_COLOUR } from "./lib/climbs.ts";
import { PLOW_FLAKE_RIM, plowLayerIds } from "./lib/plowLines.ts";
import { DEFAULT_CONFLICTS } from "./testSupport/defaultConflicts.ts";

const FLOOR = 3;
type Tier = ReturnType<typeof tiersFor>[number];

function toHex(colour: string): string | null {
  const text = colour.trim().toLowerCase();
  if (/^#[0-9a-f]{6}$/.test(text)) return text;
  const rgba = text.match(/^rgba?\(\s*(\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\s*\)$/);
  if (!rgba || (rgba[4] !== undefined && Number(rgba[4]) < 1)) return null;
  return `#${rgba.slice(1, 4).map((n) => Number(n).toString(16).padStart(2, "0")).join("")}`;
}

// What a line can lie over on the dark map, read as stressContrast.test.ts reads the light flavour's.
const SURFACE = /^(background|earth|park_|wood_|scrub_|hospital|industrial|school|pedestrian|glacier|sand|beach|aerodrome|runway|water|zoo|military|pier|buildings|other|minor|link|major$|highway$|bridges_(other|minor|link|major|highway)$|tunnel_(other|minor|link|major|highway)$)/;
function darkSurfaces(): Record<string, string> {
  const dark = flavourColours("dark") as unknown as Record<string, unknown> & { landcover?: Record<string, string> };
  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(dark)) {
    if (typeof value === "string" && SURFACE.test(key) && !key.includes("casing")) {
      const hex = toHex(value);
      if (hex) out[key] = hex;
    }
  }
  for (const [key, value] of Object.entries(dark.landcover ?? {})) {
    const hex = toHex(value);
    if (hex) out[`landcover.${key}`] = hex;
  }
  return out;
}

/** Each surface a colour is under 3:1 on. */
function under(colour: string, floor = FLOOR): string[] {
  return Object.entries(darkSurfaces())
    .filter(([, s]) => contrastRatio(colour, s) < floor)
    .map(([name, s]) => `${colour} on ${name} ${s}: ${contrastRatio(colour, s).toFixed(2)}:1`);
}

function over(foreground: string, alpha: number, background: string): string {
  const channel = (hex: string, i: number) => parseInt(hex.slice(1 + 2 * i, 3 + 2 * i), 16);
  return `#${[0, 1, 2].map((i) => Math.round(channel(foreground, i) * alpha + channel(background, i) * (1 - alpha)).toString(16).padStart(2, "0")).join("")}`;
}

/** As stressContrast.test.ts: legible by its line, or by its casing with the line 3:1 on it, or by its ring. */
function legible(tier: Tier, surface: string): number {
  const direct = contrastRatio(tier.color, surface);
  const cased = Math.min(contrastRatio(tier.casing, surface), contrastRatio(tier.color, tier.casing));
  const ringed = tier.ring ? Math.min(contrastRatio(tier.ring, surface), contrastRatio(tier.ring, tier.casing)) : 0;
  return Math.max(direct, cased, ringed);
}

const STRENGTHS = [false, true];
const HELD = [DEFAULT_PALETTE, "cvd"] as const;

test("the premise: the dark flavour has the light one's layers, ids and layout alike; only the paint differs", () => {
  const light = protomapsLayers("p", namedFlavor("light"), { lang: "en" }) as Array<Record<string, unknown>>;
  const dark = protomapsLayers("p", namedFlavor("dark"), { lang: "en" }) as Array<Record<string, unknown>>;
  assert.deepEqual(dark.map((l) => l.id), light.map((l) => l.id));
  dark.forEach((layer, i) => {
    const { paint: _d, ...restDark } = layer;
    const { paint: _l, ...restLight } = light[i];
    assert.deepEqual(restDark, restLight, String(layer.id));
  });
  // And so with this app's changes (withClearRoadLabels): the switch is paint alone, layer by layer.
  const ours = { light: basemapLayers("light", false) as Array<{ id: string }>, dark: basemapLayers("dark", false) as Array<{ id: string }> };
  assert.deepEqual(ours.dark.map((l) => l.id), ours.light.map((l) => l.id));
  const changes = basemapPaintChanges(ours.light, ours.dark);
  assert.ok(changes.length > 40, `${changes.length} paint changes`);
  assert.ok(changes.some((c) => c.id === "earth" && c.name === "fill-color"));
});

test("the dark flavour's background is its earth, so beyond the archive is as dark as the land; the light one's ground is this app's (lightGround.test.ts)", () => {
  assert.equal(flavourColours("dark").background, flavourColours("dark").earth);
});

test("the dark map's land is lifted off near-black (the owner, 2026-11-01: \"almost pure black\"), still darker than its roads", () => {
  const dark = flavourColours("dark");
  assert.ok(relativeLuminance(toHex(dark.earth)!) > relativeLuminance(toHex(namedFlavor("dark").earth)!) * 1.4, "the land a few shades up");
  assert.ok(relativeLuminance(toHex(dark.buildings)!) > relativeLuminance(toHex(dark.earth)!), "buildings show on the land");
  assert.ok(relativeLuminance(toHex(dark.minor_a)!) > relativeLuminance(toHex(dark.buildings)!), "streets show between the buildings");
  assert.ok(relativeLuminance(toHex(dark.earth)!) < 0.05, "still a dark map");
});

test("DARK_MAP.topSurface is the dark map's lightest surface, the worst case a light-map colour is checked on", () => {
  const lightest = Object.values(darkSurfaces()).reduce((a, b) => (relativeLuminance(b) > relativeLuminance(a) ? b : a));
  assert.equal(DARK_MAP.topSurface, lightest);
  assert.ok(Object.keys(darkSurfaces()).length >= 20);
});

test("the light map's tiers are untouched: tiersFor without the dark map is as before, and the dark map changes the casing alone", () => {
  for (const palette of Object.keys(PALETTES)) {
    for (const strong of STRENGTHS) {
      const light = tiersFor(palette, strong);
      assert.deepEqual(tiersFor(palette, strong, false), light);
      tiersFor(palette, strong, true).forEach((tier: Tier & { darkMap?: boolean }, i: number) => {
        const { casing: _c, gap, darkMap: _d, half, ...rest } = tier;
        const { casing: _lc, gap: lightGap, half: lightHalf, ...lightRest } = light[i];
        // LTS 4's edge is a pale red, not a closed road's white (2026-12-24); the gaps show the casing, as the map draws them.
        const edge = tier.tier === 4 ? DARK_MAP.redCasing : DARK_MAP.casing;
        assert.equal(gap, tier.casing === light[i].casing || tier.tier === 2 ? lightGap : tier.casing, `${palette} ${tier.short}'s gaps`);
        assert.deepEqual(rest, lightRest, `${palette} ${tier.short}`);
        assert.ok(tier.casing === light[i].casing || tier.casing === edge);
        // A half step keeps its colour; its ring or casing alone may change.
        assert.equal(half?.color, lightHalf?.color);
        for (const part of ["ring", "casing"] as const) assert.ok(half?.[part] === lightHalf?.[part] || half?.[part] === edge, `${tier.short} half ${part}`);
      });
    }
  }
});

for (const palette of HELD) {
  for (const strong of STRENGTHS) {
    test(`${palette}${strong ? " (accessibility on)" : ""}: on the dark map every tier is 3:1 from every surface (the light map's reported breaks aside)`, () => {
      const failures: string[] = [];
      for (const [name, colour] of Object.entries(darkSurfaces())) {
        for (const tier of tiersFor(palette, strong, true)) {
          const ratio = legible(tier, colour);
          if (ratio < FLOOR) failures.push(`${tier.short} on ${name} ${colour}: ${ratio.toFixed(2)}:1`);
        }
      }
      const reported = palette === DEFAULT_PALETTE ? DEFAULT_CONFLICTS.lineOnEdgeBelowThreeToOne : [];
      assert.deepEqual(failures.filter((f) => !reported.some((short) => f.startsWith(`${short} `))), []);
    });

    test(`${palette}${strong ? " (accessibility on)" : ""}: on the dark map a half step is 3:1 from every surface by its line, casing or ring`, () => {
      const failures: string[] = [];
      for (const tier of tiersFor(palette, strong, true)) {
        if (!tier.half) continue;
        const half = { ...tier, ...tier.half } as Tier;
        for (const [name, colour] of Object.entries(darkSurfaces())) {
          const ratio = legible(half, colour);
          if (ratio < FLOOR) failures.push(`${tier.short}'s half step on ${name}: ${ratio.toFixed(2)}:1`);
        }
      }
      assert.deepEqual(failures, []);
    });

    test(`${palette}${strong ? " (accessibility on)" : ""}: on the dark map a faint line's edge is light, and 3:1 from every surface`, () => {
      const failures: string[] = [];
      for (const tier of tiersFor(palette, strong, true)) {
        const edge = faintEdgeColour(tier);
        assert.equal(edge, DARK_MAP.edge);
        for (const [name, colour] of Object.entries(darkSurfaces())) {
          const ratio = contrastRatio(over(edge, FAINT.edgeOpacity, colour), colour);
          if (ratio < FLOOR) failures.push(`${tier.short} edge on ${name}: ${ratio.toFixed(2)}:1`);
        }
      }
      assert.deepEqual(failures, []);
    });

    test(`${palette}${strong ? " (accessibility on)" : ""}: on the dark map the unpaved and gravel lines are 3:1 by their line or casing`, () => {
      const failures: string[] = [];
      for (const tier of tiersFor(palette, strong, true)) {
        for (const [kind, color, casing] of [
          ["unpaved", tier.unpavedColor, tier.unpavedCasing],
          ["gravel", tier.gravelColor, tier.gravelCasing],
        ] as const) {
          for (const [name, colour] of Object.entries(darkSurfaces())) {
            const ratio = Math.max(contrastRatio(color, colour), Math.min(contrastRatio(casing, colour), contrastRatio(color, casing)));
            if (ratio < FLOOR) failures.push(`${tier.short} ${kind} on ${name}: ${ratio.toFixed(2)}:1`);
          }
        }
      }
      assert.deepEqual(failures, []);
    });
  }
}

test("the premise: without its dark-map casing the default's LTS 4 and the colour-blind-friendly LTS 3 are under 3:1 on the dark map", () => {
  const lts4 = tiersFor(DEFAULT_PALETTE)[3];
  assert.ok(legible(lts4, DARK_MAP.topSurface) < FLOOR);
  assert.ok(legible(tiersFor("cvd")[2], DARK_MAP.topSurface) < FLOOR);
  assert.equal(tiersFor(DEFAULT_PALETTE, false, true)[3].casing, DARK_MAP.redCasing);
  assert.equal(tiersFor("cvd", false, true)[2].casing, DARK_MAP.casing);
});

test("the route's casing on the dark map: the blue and the slate have light variants 3:1 on every dark surface; the light map's stay", () => {
  assert.deepEqual(under(ROUTE_BLUE_DARK_MAP), []);
  assert.deepEqual(under(ROUTE_CASING_CVD_DARK_MAP), []);
  // The premise: the light map's casings are under 3:1 there.
  assert.ok(under(ROUTE_BLUE).length > 0 && under(ROUTE_CASING_CVD).length > 0);
  // The slate's own rule, LTS 2 3:1 from the casing, still holds.
  assert.ok(contrastRatio(ROUTE_CASING_CVD_DARK_MAP, PALETTES.cvd[2].color) >= FLOOR);
  assert.equal(casingOnMap(ROUTE_BLUE, false), ROUTE_BLUE);
  assert.equal(casingOnMap(ROUTE_CASING_CVD, false), ROUTE_CASING_CVD);
  assert.equal(casingOnMap(ROUTE_BLUE, true), ROUTE_BLUE_DARK_MAP);
  assert.equal(casingOnMap(ROUTE_CASING_CVD, true), ROUTE_CASING_CVD_DARK_MAP);
  // A route choice's own colour is left as it is.
  assert.equal(casingOnMap("#1f2937", true), "#1f2937");
});

test("the mountain-bike trails on the dark map: their white edge carries them, and their signs' white outline shows", () => {
  assert.deepEqual(under(MTB_HALO.color), []);
  for (const { color, name } of [...MTB_LEVELS, { color: MTB_TRAIL.color, name: "unrated" }]) assert.ok(contrastRatio(color, MTB_HALO.color) >= FLOOR, name);
  // The black diamond is near black: its white outline is what shows on the dark map.
  assert.deepEqual(under(MTB_SIGN.outlineColor), []);
  assert.ok(MTB_SIGN.outline >= 2, "an outline wide enough to read");
});

test("the Scenic casing's dark-map teal is 3:1 on every dark surface, and no stress, rail, route or mountain-bike colour", () => {
  assert.deepEqual(under(SCENIC_DARK_COLOUR), []);
  assert.ok(under(SCENIC_COLOUR).length > 0, "the premise: the teal is under 3:1 there");
  const taken = new Set<string>();
  for (const palette of Object.values(PALETTES) as Array<Record<string, Record<string, string>>>) {
    for (const tier of Object.values(palette)) for (const value of Object.values(tier)) taken.add(String(value).toLowerCase());
  }
  for (const f of FACILITIES as Array<{ color: string }>) taken.add(f.color.toLowerCase());
  for (const l of MTB_LEVELS as Array<{ color: string }>) taken.add(l.color.toLowerCase());
  for (const c of [ROUTE_BLUE, ROUTE_BLUE_DARK_MAP, MTB_TRAIL.color]) taken.add(c.toLowerCase());
  assert.ok(!taken.has(SCENIC_DARK_COLOUR));
  assert.equal((scenicCasingLayer("s", currentTiers(), false) as { paint: Record<string, unknown> }).paint["line-color"], darkMapOn() ? SCENIC_DARK_COLOUR : SCENIC_COLOUR);
  const viewpoint = (dark: boolean) => (scenicPointLayers(dark).find((l) => l.id === "scenic-viewpoints") as { paint: Record<string, unknown> }).paint["circle-stroke-color"];
  assert.equal(viewpoint(false), SCENIC_COLOUR);
  assert.equal(viewpoint(true), SCENIC_DARK_COLOUR);
});

test("the masks darken what is outside on the dark map, and their edges are 3:1 on the dark surfaces, masked or not", () => {
  for (const [name, surface] of Object.entries(darkSurfaces())) {
    const masked = over(MASK_DARK, Number(DARK_PAINT["coverage-mask"]["fill-opacity"]), surface);
    assert.ok(relativeLuminance(masked) <= relativeLuminance(surface), `${name}: the mask lightens it`);
    assert.ok(contrastRatio(MASK_EDGE_DARK, masked) >= FLOOR, `edge on masked ${name}`);
  }
  assert.deepEqual(under(MASK_EDGE_DARK), []);
  // Every layer darkPaint paints exists by that id, and has a light paint to go back to.
  const light = new Map(overlayLightPaint().map((l) => [l.id, l.paint ?? {}]));
  for (const [id, paint] of Object.entries(DARK_PAINT)) {
    assert.ok(light.has(id), id);
    for (const name of Object.keys(paint)) assert.notEqual(light.get(id)?.[name], undefined, `${id} ${name}`);
  }
  assert.ok(coverageMaskLayers().every((l) => l.id in DARK_PAINT) && DC_MASK_LAYERS.every((l) => l.id in DARK_PAINT));
  assert.ok(SCENIC_CASING_LAYER in DARK_PAINT);
});

test("the route before the last change is 3:1 on every dark surface, as it is on every light one", () => {
  const { paint } = withDarkPaint({ id: GHOST_LAYER, paint: GHOST_PAINT }, true);
  for (const [colour, surfaces] of [[paint["line-color"], darkSurfaces()], [GHOST_PAINT["line-color"], baseSurfaces()]] as const) {
    for (const [name, surface] of Object.entries(surfaces)) assert.ok(contrastRatio(over(colour, paint["line-opacity"], surface), surface) >= FLOOR, `${colour} on ${name}`);
  }
});

test("a very long trip's ways: 3:1 on every dark surface, and told apart with any color vision, on dark and light", () => {
  for (const color of WAY_COLORS_DARK) for (const [name, surface] of Object.entries(darkSurfaces())) assert.ok(contrastRatio(color, surface) >= FLOOR, `${color} on ${name}`);
  for (const colors of [WAY_COLORS, WAY_COLORS_DARK]) for (const vision of VISIONS) assert.ok(closestPair(colors, vision).delta >= 10, `${colors} ${vision} ${closestPair(colors, vision).delta}`);
});

test("withDarkPaint: the dark paint over the layer's own on the dark map; the layer as given on the light one", () => {
  const layer = { ...coverageMaskLayers()[0] };
  assert.deepEqual(withDarkPaint(layer, false), layer);
  assert.deepEqual(withDarkPaint(layer, true).paint, { ...layer.paint, ...DARK_PAINT["coverage-mask"] });
  const other = { id: "route-line", paint: { "line-color": "#123456" } };
  assert.equal(withDarkPaint(other, true), other);
});

test("the station icons' ring on the dark map is light and 3:1 on every dark surface; the light map's ring stays", () => {
  assert.deepEqual(under(OUTLINE_DARK_MAP), []);
  assert.ok(under(OUTLINE).length > 0, "the premise: the dark ring vanishes");
  const edgePixel = (ring: string) => {
    const icon = stationIcon(["#bf0d3e"], "circle", 2, undefined, ring);
    const y = Math.floor(icon.height / 2);
    const i = (y * icon.width + 1) * 4;
    return `#${Array.from(icon.data.slice(i, i + 3)).map((n) => n.toString(16).padStart(2, "0")).join("")}`;
  };
  assert.equal(edgePixel(OUTLINE), OUTLINE);
  assert.equal(edgePixel(OUTLINE_DARK_MAP), OUTLINE_DARK_MAP);
  assert.deepEqual(stationIcon(["#bf0d3e"], "circle", 2), stationIcon(["#bf0d3e"], "circle", 2, undefined, OUTLINE));
});

test("the map's focus ring on the dark map: light outside, dark inside, 3:1 on every dark surface; the light map's is unchanged", () => {
  const css = readFileSync(new URL("./styles.css", import.meta.url), "utf8");
  const block = css.match(new RegExp(`:root\\.${MAP_DARK_CLASS} \\{([^}]*)\\}`))?.[1] ?? "";
  const pick = (name: string) => block.match(new RegExp(`${name}:\\s*(#[0-9a-fA-F]{6})`))?.[1].toLowerCase() ?? "";
  const ring = pick("--map-focus");
  const inner = pick("--map-focus-inner");
  assert.match(ring, /^#[0-9a-f]{6}$/);
  assert.deepEqual(under(ring), []);
  assert.ok(contrastRatio(ring, inner) >= FLOOR);
  for (const light of [ROUTE_BLUE_DARK_MAP, ROUTE_CASING_CVD_DARK_MAP, OUTLINE_DARK_MAP, SCENIC_DARK_COLOUR]) assert.ok(contrastRatio(inner, light) >= FLOOR, light);
});

test("what already carries a white edge needs no dark-map colour: the climbs' markers and a fresh or faded rider's mark", () => {
  // Both are drawn inside a white edge (climbs.ts climbIcon, rideDotsLayer.ts dotImage), which is what meets the map.
  assert.deepEqual(under("#ffffff"), []);
  assert.ok(contrastRatio("#ffffff", CLIMB_COLOUR) >= FLOOR);
  for (const colour of Object.values(ROLE_COLOURS)) assert.ok(contrastRatio("#ffffff", colour) >= FLOOR, colour);
});

test("a two-minute-old rider's ring on the dark map: the role's colour inside a white edge, 3:1 both ways; the light map's ring is as it was", () => {
  // The premise: the role's colour alone, as the light map's ring is drawn, is under 3:1 on the dark map.
  assert.ok(Object.values(ROLE_COLOURS).some((colour) => under(colour).length > 0));
  const at = (raster: { width: number; data: Uint8Array }, x: number, y: number) => {
    const i = (y * raster.width + x) * 4;
    return raster.data[i + 3] < 255 ? null : `#${Array.from(raster.data.slice(i, i + 3)).map((n) => n.toString(16).padStart(2, "0")).join("")}`;
  };
  for (const role of Object.keys(ROLE_COLOURS) as Array<keyof typeof ROLE_COLOURS>) {
    const dark = dotImage(role, "ring", 4, true);
    const light = dotImage(role, "ring", 4, false);
    // Along the middle row from the left edge: the first solid pixels meet the map.
    const y = Math.floor(dark.height / 2) + (role === "lead" ? 6 : 0);
    const row = (r: typeof dark) => Array.from({ length: r.width }, (_, x) => at(r, x, y)).filter((c): c is string => c !== null);
    const darkRow = row(dark);
    assert.equal(darkRow[0], HOLE, `${role}: the dark ring's edge is white`);
    assert.ok(darkRow.includes(ROLE_COLOURS[role]), `${role}: and its colour inside`);
    assert.deepEqual(under(darkRow[0]), [], role);
    assert.ok(contrastRatio(HOLE, ROLE_COLOURS[role]) >= FLOOR, role);
    assert.ok(!row(light).includes(HOLE), `${role}: the light ring has no white`);
    assert.deepEqual(dotImage(role, "ring", 4), light, "the light map's by default");
    // Fresh and faded are the same on both maps.
    for (const f of ["fresh", "faded"] as const) assert.deepEqual(dotImage(role, f, 2, true), dotImage(role, f, 2, false));
  }
});

test("an alert pin's ring on the dark map is light red, 3:1 on every dark surface; the light map's is the alert's red", () => {
  assert.ok(under(ALERT).length > 0, "the premise");
  assert.deepEqual(under(ALERT_RING_DARK_MAP), []);
  assert.equal(alertStroke(false).at(-1), ALERT);
  assert.equal(alertStroke(true).at(-1), ALERT_RING_DARK_MAP);
  // The switch in place: the ring images and the pins' ring.
  const updated: string[] = [];
  const painted: Array<[string, string, unknown]> = [];
  setRideDotsFlavour(
    {
      hasImage: () => true,
      getLayer: (id: string) => (id === ALERTS_LAYER ? {} : undefined),
      updateImage: (id: string) => void updated.push(id),
      setPaintProperty: (id: string, name: string, value: unknown) => void painted.push([id, name, value]),
    },
    2,
    true,
  );
  assert.deepEqual(updated.sort(), Object.keys(ROLE_COLOURS).map((role) => `ride-dot-${role}-ring`).sort());
  assert.deepEqual(painted, [[ALERTS_LAYER, "circle-stroke-color", alertStroke(true)]]);
  const mapView = readFileSync(new URL("./MapView.tsx", import.meta.url), "utf8");
  assert.match(mapView, /setRideDotsFlavour\(mapRef\.current, iconPixelRatio\(\), dark\);/);
});

test("street and trail names on the dark map: light text on the Protomaps dark flavour's label halo, as legible as on the light map", () => {
  const dark = namedFlavor("dark") as unknown as Record<string, string>;
  assert.equal(ROAD_LABEL.darkHalo, dark.roads_label_minor_halo);
  assert.equal(ROAD_LABEL.darkHalo, dark.roads_label_major_halo);
  for (const strong of STRENGTHS) {
    const paint = roadLabelPaint(strong, true);
    assert.equal(paint["text-halo-color"], ROAD_LABEL.darkHalo);
    // A trail name's own colour, where it has no blaze (blazeLabels.test.ts and lib/blazeNames.test.ts hold the blazes').
    for (const colour of [paint["text-color"] as string, (trailLabelPaint(strong, true)["text-color"] as string[]).at(-1) as string]) {
      const ratio = contrastRatio(colour, ROAD_LABEL.darkHalo);
      assert.ok(ratio >= (strong ? 15 : 7), `${strong ? "strong" : "plain"} ${colour} ${ratio.toFixed(2)}:1 on the dark halo`);
    }
    assert.equal((trailLabelPaint(strong, true)["text-halo-color"] as string[]).at(-1), ROAD_LABEL.darkHalo);
    // The light map's are as they were.
    assert.equal(roadLabelPaint(strong, false)["text-halo-color"], "#ffffff");
    assert.equal((trailLabelPaint(strong, false)["text-halo-color"] as string[]).at(-1), "#ffffff");
  }
  // The dark flavour's layers carry it, so the switch in place sets it (and the palette's repaint keeps it).
  const named = (flavour: "light" | "dark") => (basemapLayers(flavour, false) as Array<{ id: string; paint?: Record<string, unknown> }>).filter((l) => ROAD_LABEL_LAYER_IDS.includes(l.id));
  for (const layer of named("dark")) assert.equal(layer.paint?.["text-halo-color"], ROAD_LABEL.darkHalo, layer.id);
  for (const layer of named("light")) assert.equal(layer.paint?.["text-halo-color"], "#ffffff", layer.id);
  const changes = basemapPaintChanges(basemapLayers("light", false), basemapLayers("dark", false));
  assert.ok(changes.some((c) => c.id === "roads_labels_minor" && c.name === "text-halo-color" && c.value === ROAD_LABEL.darkHalo));
  setDarkMap(true);
  try {
    assert.equal(roadLabelPaint(false)["text-halo-color"], ROAD_LABEL.darkHalo, "the palette's repaint (mapGlue.ts) follows the map");
  } finally {
    setDarkMap(false);
  }
});

/** The worst ratio of a line on a casing (each at its opacity) on the dark surfaces: by its line, or its casing with the line 3:1 on it. */
function casedWorst(line: string, lineOpacity: number, casing: string, casingOpacity: number): number {
  let worst = Infinity;
  for (const surface of Object.values(darkSurfaces())) {
    const edge = over(casing, casingOpacity, surface);
    const drawn = over(line, lineOpacity, edge);
    worst = Math.min(worst, Math.max(contrastRatio(drawn, surface), Math.min(contrastRatio(edge, surface), contrastRatio(drawn, edge))));
  }
  return worst;
}

test("Go's other routes on the dark map: their white edge is solid, so each is 3:1 by its edge; the light map's edge is as it was", () => {
  const colours = [CHOICE_DIRECT, CHOICE_TRAILMAXXED, CHOICE_OTHER, ROUTE_BLUE, ROUTE_CASING_CVD];
  // The premise: at the light map's 0.7 the faint line is under 3:1 from its edge there.
  assert.ok(colours.some((c) => casedWorst(c, CHOICE_LINE_OPACITY, "#ffffff", CHOICE_CASING_OPACITY) < FLOOR));
  const opacity = Number(DARK_PAINT[CHOICE_CASING_LAYER]["line-opacity"]);
  for (const colour of colours) assert.ok(casedWorst(colour, CHOICE_LINE_OPACITY, "#ffffff", opacity) >= FLOOR, colour);
  assert.equal(withDarkPaint({ id: CHOICE_CASING_LAYER, paint: { "line-opacity": CHOICE_CASING_OPACITY } }, false).paint["line-opacity"], CHOICE_CASING_OPACITY);
});

test("closures on the dark map need no colour of their own: the white casing meets the map and the red and amber are 3:1 on it", () => {
  for (const colour of [CLOSED_RED, LANE_AMBER]) {
    assert.ok(under(colour).length > 0, `the premise: ${colour} alone is under 3:1 there`);
    assert.ok(casedWorst(colour, 1, "#ffffff", 1) >= FLOOR, colour);
  }
  // The white casing under every line drawn is checked on the rendered map (MapView.test.tsx).
});

test("a closed station's grey ring is a light grey on the dark map, 3:1 on every dark surface; the light map's stays", () => {
  assert.ok(under(CLOSED_RING).length > 0, "the premise: the mid grey vanishes");
  assert.deepEqual(under(CLOSED_RING_DARK_MAP), []);
  const edgePixel = (ring?: string) => {
    const icon = closedStationIcon("circle", 2, undefined, ring);
    const y = Math.floor(icon.height / 2);
    const i = (y * icon.width + 1) * 4;
    return `#${Array.from(icon.data.slice(i, i + 3)).map((n) => n.toString(16).padStart(2, "0")).join("")}`;
  };
  assert.equal(edgePixel(), CLOSED_RING);
  assert.equal(edgePixel(CLOSED_RING_DARK_MAP), CLOSED_RING_DARK_MAP);
  const updated = new Map<string, Uint8Array>();
  setRailFlavour({ hasImage: () => true, getLayer: () => undefined, setPaintProperty: () => undefined, updateImage: (id: string, image: { data: Uint8Array }) => void updated.set(id, image.data) }, [], "#8a6500", 2, true);
  assert.deepEqual(updated.get(closedIconId("circle")), closedStationIcon("circle", 2, undefined, CLOSED_RING_DARK_MAP).data, "the switch draws it again");
});

test("topo lines on the dark map: light browns 3:1 on every dark surface, the index line the stronger, the label light on a dark halo", () => {
  assert.ok(under(TOPO_COLOURS.line).length > 0 && under(TOPO_COLOURS.index).length > 0, "the premise");
  assert.deepEqual(under(TOPO_DARK_COLOURS.line), []);
  assert.deepEqual(under(TOPO_DARK_COLOURS.index), []);
  assert.ok(contrastRatio(TOPO_DARK_COLOURS.index, DARK_MAP.topSurface) > contrastRatio(TOPO_DARK_COLOURS.line, DARK_MAP.topSurface), "index stronger");
  assert.ok(contrastRatio(TOPO_DARK_COLOURS.label, TOPO_DARK_COLOURS.halo) >= 4.5);
  assert.equal(TOPO_DARK_COLOURS.halo, ROAD_LABEL.darkHalo);
  // The light map's layers are as they were; the dark ones and the switch's table name every topo layer.
  const light = topoLayers(true, false) as Array<{ id: string; paint: Record<string, unknown> }>;
  assert.ok(light.every((l) => [TOPO_COLOURS.line, TOPO_COLOURS.index, TOPO_COLOURS.label].includes(l.paint["line-color"] as never) || l.paint["text-color"] === TOPO_COLOURS.label));
  const table = overlayDarkPaint();
  for (const layer of light) assert.ok(layer.id in table, layer.id);
});

test("every layer the switch paints dark has a light paint to go back to", () => {
  const light = new Map(overlayLightPaint().map((l) => [l.id, l.paint ?? {}]));
  for (const [id, paint] of Object.entries(overlayDarkPaint())) {
    assert.ok(light.has(id), id);
    for (const name of Object.keys(paint)) assert.notEqual(light.get(id)?.[name], undefined, `${id} ${name}`);
  }
});

test("offline: a ride keeps both flavours' sprites, so a dusk or tunnel switch with no signal still has its icons", () => {
  assert.deepEqual(bothSprites(spriteFor("https://x.example", "light")), [spriteFor("https://x.example", "light"), spriteFor("https://x.example", "dark")]);
  assert.deepEqual(bothSprites(spriteFor("https://x.example", "dark")), [spriteFor("https://x.example", "light"), spriteFor("https://x.example", "dark")]);
  assert.deepEqual(bothSprites("https://x.example/other"), ["https://x.example/other"]);
  setCorridorStyle("https://x.example/basemap/fonts/{fontstack}/{range}.pbf", spriteFor("https://x.example", "light"), [], () => "");
  const urls = styleExtraUrls();
  for (const flavour of ["light", "dark"] as const) assert.ok(urls.some((u) => u.startsWith(`${spriteFor("https://x.example", flavour)}`) && u.endsWith(".png")), flavour);
});

// --- When the map is dark ----------------------------------------------------------------------------------------

const DC: [number, number] = [-77.03, 38.9];
/** 2026-11-01 in Washington (EDT until 2 am, then EST): noon and 10 pm local. */
const NOON = Date.UTC(2026, 10, 1, 17, 0);
const NIGHT = Date.UTC(2026, 10, 2, 3, 0);

test("dark between civil dusk and civil dawn, light between", () => {
  assert.equal(isDark(NOON, DC[1], DC[0]), false);
  assert.equal(isDark(NIGHT, DC[1], DC[0]), true);
  const next = nextLightChange(NOON, DC[1], DC[0]);
  assert.ok(next !== null && next > NOON && next - NOON < 12 * 3600_000, "the next change from noon is the evening's dusk");
  assert.equal(isDark(next! + 1000, DC[1], DC[0]), true);
  assert.equal(isDark(next! - 1000, DC[1], DC[0]), false);
});

test("the flavour: dark in the dark theme; in the light theme, dark only on the bike after dusk", () => {
  const at = DC;
  assert.equal(mapFlavourFor({ themeDark: true, onBike: false, now: NOON, at }), "dark");
  assert.equal(mapFlavourFor({ themeDark: false, onBike: false, now: NOON, at }), "light");
  assert.equal(mapFlavourFor({ themeDark: false, onBike: false, now: NIGHT, at }), "light");
  assert.equal(mapFlavourFor({ themeDark: false, onBike: true, now: NOON, at }), "light");
  assert.equal(mapFlavourFor({ themeDark: false, onBike: true, now: NIGHT, at }), "dark");
});

test("Always light keeps the bike's map light from sunset to sunrise; a tunnel still turns it dark (the owner, 2026-12-08)", () => {
  // Found on beta before sunrise: Colors set to Always light, Go and Plan light, Ride dark.
  const at = DC;
  assert.equal(mapFlavourFor({ themeDark: false, onBike: true, now: NIGHT, at, alwaysLight: true }), "light");
  assert.equal(mapFlavourFor({ themeDark: false, onBike: true, now: NOON, at, alwaysLight: true }), "light");
  assert.equal(mapFlavourFor({ themeDark: false, onBike: true, now: NIGHT, at, alwaysLight: true, tunnel: true }), "dark");
});

/** A map that keeps what is set on it. */
function fakeMap(ids: readonly string[]) {
  const paint = new Map<string, unknown>();
  const sprites: string[] = [];
  return {
    paint,
    sprites,
    getLayer: (id: string) => (ids.includes(id) ? { id } : undefined),
    setPaintProperty: (id: string, name: string, value: unknown) => {
      assert.ok(ids.includes(id), `paint set on ${id}, not on the map`);
      paint.set(`${id}|${name}`, value);
    },
    setSprite: (url: string) => {
      sprites.push(url);
    },
  };
}

test("the switch is in place: the base paint, the sprite, the root's class, the overlay's colours by the palette's repaint, and back", () => {
  const ids = [...(basemapLayers("light") as Array<{ id: string }>).map((l) => l.id), "coverage-sea", "coverage-land", "coverage-mask", "coverage-edge", "route-casing", "stress-lts1"];
  const map = fakeMap(ids);
  const classes = new Set<string>();
  const root = { classList: { toggle: (name: string, on: boolean) => (on ? classes.add(name) : classes.delete(name)) } };
  let told = 0;
  const stop = subscribePalette(() => {
    told += 1;
  });
  try {
    const keyBefore = styleKey();
    applyMapFlavour(map, "light", "dark", "https://x.example", undefined, root);
    assert.equal(darkMapOn(), true);
    assert.notEqual(styleKey(), keyBefore, "the style key changes, so the overlays that rebuild by it do");
    assert.equal(told, 1, "the palette's listeners repaint the stress lines and the route");
    assert.deepEqual(map.sprites, [spriteFor("https://x.example", "dark")]);
    assert.ok(classes.has(MAP_DARK_CLASS));
    assert.equal(map.paint.get("earth|fill-color"), flavourColours("dark").earth);
    assert.equal(map.paint.get("coverage-land|fill-color"), flavourColours("dark").earth);
    assert.equal(map.paint.get("coverage-sea|fill-color"), flavourColours("dark").water);
    assert.equal(map.paint.get("coverage-mask|fill-color"), MASK_DARK);
    // Nothing the base map does not have is touched: the route and the stress lines are the palette's.
    assert.ok(![...map.paint.keys()].some((k) => k.startsWith("route-") || k.startsWith("stress-")));
    assert.equal(routePaint(true, false).casingColor, casingOnMap(ROUTE_BLUE, true));
    assert.equal(currentTiers()[0].darkMap, true);

    applyMapFlavour(map, "dark", "light", "https://x.example", undefined, root);
    assert.equal(darkMapOn(), false);
    assert.equal(told, 2);
    assert.equal(map.paint.get("earth|fill-color"), flavourColours("light").earth);
    assert.equal(map.paint.get("coverage-land|fill-color"), flavourColours("light").earth);
    assert.equal(map.paint.get("coverage-sea|fill-color"), flavourColours("light").water);
    assert.equal(map.paint.get("coverage-mask|fill-color"), coverageMaskLayers()[0].paint["fill-color"]);
    assert.ok(!classes.has(MAP_DARK_CLASS));
    assert.equal(map.sprites.at(-1), spriteFor("https://x.example", "light"));
    assert.equal(routePaint(true, false).casingColor, ROUTE_BLUE);

    // The same flavour again sets no base paint and no sprite.
    const before = map.sprites.length;
    applyMapFlavour(map, "light", "light", "https://x.example", undefined, root);
    assert.equal(map.sprites.length, before);
    assert.equal(told, 2);
  } finally {
    stop();
    setDarkMap(false);
  }
});

test("applyDarkPaint leaves a layer not on the map alone (it takes its paint when added)", () => {
  const map = fakeMap(["coverage-edge"]);
  applyDarkPaint(map, true, overlayLightPaint());
  assert.deepEqual([...map.paint.keys()], ["coverage-edge|line-color", "coverage-edge|line-width"]);
});

// The labels and lines a review found still white-haloed or near-black on the dark map (the owner, 2026-11-01: battery audit).
type Painted = { id: string; paint?: Record<string, unknown> };
/** The plain colours in a text-color: a colour, or a case expression's outcomes. */
function textColours(value: unknown): string[] {
  if (typeof value === "string") return [value];
  const expr = value as unknown[];
  return expr.filter((part, i) => typeof part === "string" && i > 0 && (i % 2 === 0 || i === expr.length - 1)) as string[];
}

test("place names on the dark map: light text on the street names' dark halo, 7:1 (15:1 with the switch); the light map's as they were", () => {
  for (const strong of STRENGTHS) {
    for (const id of PLACE_LABEL_LAYER_IDS) {
      const dark = placeLabelPaint(id, strong, true);
      assert.equal(dark["text-halo-color"], ROAD_LABEL.darkHalo, id);
      const ratio = contrastRatio(dark["text-color"] as string, ROAD_LABEL.darkHalo);
      assert.ok(ratio >= (strong ? 15 : 7), `${id} ${strong ? "strong" : "plain"} ${ratio.toFixed(2)}:1`);
      const kind = id === "places_subplace" ? PLACE_LABEL.neighbourhood : PLACE_LABEL.town;
      assert.deepEqual(placeLabelPaint(id, strong, false), {
        "text-color": strong ? kind.strongColor : kind.color,
        "text-halo-color": "#ffffff",
        "text-halo-width": strong ? PLACE_LABEL.strongHaloWidth : PLACE_LABEL.haloWidth,
        "text-halo-blur": 0,
      });
    }
  }
  // A town still reads above a neighbourhood: the lighter of the two on the dark halo.
  assert.ok(contrastRatio(PLACE_LABEL.dark.town, ROAD_LABEL.darkHalo) > contrastRatio(PLACE_LABEL.dark.neighbourhood, ROAD_LABEL.darkHalo));
  // The dark flavour's layers carry it, and the palette's repaint (mapGlue.ts) follows the map.
  for (const layer of (basemapLayers("dark", false) as Painted[]).filter((l) => PLACE_LABEL_LAYER_IDS.includes(l.id))) assert.equal(layer.paint?.["text-halo-color"], ROAD_LABEL.darkHalo, layer.id);
  setDarkMap(true);
  try {
    assert.equal(placeLabelPaint("places_locality", false)["text-halo-color"], ROAD_LABEL.darkHalo);
  } finally {
    setDarkMap(false);
  }
});

test("points of interest, water, islands and house numbers on the dark map: a light tint of each colour, 7:1 on the dark halo; the light map's as they were", () => {
  const named = OTHER_LABEL_LAYER_IDS.filter((id) => id !== "roads_shields");
  const dark = (basemapLayers("dark", false) as Painted[]).filter((l) => named.includes(l.id));
  const light = (basemapLayers("light", false) as Painted[]).filter((l) => named.includes(l.id));
  assert.equal(dark.length, named.length);
  for (const layer of dark) {
    assert.equal(layer.paint?.["text-halo-color"], ROAD_LABEL.darkHalo, layer.id);
    for (const colour of textColours(layer.paint?.["text-color"])) {
      const ratio = contrastRatio(colour, ROAD_LABEL.darkHalo);
      assert.ok(ratio >= 7, `${layer.id} ${colour} ${ratio.toFixed(2)}:1`);
    }
  }
  for (const layer of light) {
    assert.equal(layer.paint?.["text-halo-color"], "#ffffff", layer.id);
    for (const colour of textColours(layer.paint?.["text-color"])) assert.ok(contrastRatio(colour, "#ffffff") >= 7, `${layer.id} ${colour}`);
  }
  const pois = light.find((l) => l.id === "pois")!;
  assert.deepEqual(textColours(pois.paint?.["text-color"]), [...OTHER_LABEL.poiColors.map(([, colour]) => colour), OTHER_LABEL.poiOther], "the light map's park green and the rest");
  assert.equal(OTHER_LABEL.dark.poiColors.length, OTHER_LABEL.poiColors.length, "a dark tint for each kind");
});

test("Metro and rail station names on the dark map: light on the dark halo, the closed grey 4.5:1 or more; the light map's as they were", () => {
  const dark = stationNamePaint(true);
  assert.equal(dark["text-halo-color"], ROAD_LABEL.darkHalo);
  for (const colour of [STATION_NAME.darkColor, STATION_NAME.darkClosed]) assert.ok(contrastRatio(colour, ROAD_LABEL.darkHalo) >= 4.5, colour);
  assert.ok(contrastRatio(STATION_NAME.darkColor, ROAD_LABEL.darkHalo) >= 7);
  assert.deepEqual(stationNamePaint(false), {
    "text-color": ["case", ["==", ["get", "closed"], true], "#4b5563", "#1f2937"],
    "text-halo-color": "#ffffff",
    "text-halo-width": ROAD_LABEL.haloWidth,
  });
  assert.deepEqual((railLayers().find((l) => l.id === RAIL_LAYERS.names) as Painted).paint, stationNamePaint(false), "added on the light map as before");
  // The switch in place paints them.
  const painted: Array<[string, string, unknown]> = [];
  setRailFlavour({ hasImage: () => false, getLayer: (id: string) => (id === RAIL_LAYERS.names ? {} : undefined), setPaintProperty: (id: string, name: string, value: unknown) => void painted.push([id, name, value]), updateImage: () => undefined }, [], "#8a6500", 2, true);
  assert.deepEqual(painted, Object.entries(dark).map(([name, value]) => [RAIL_LAYERS.names, name, value]));
});

test("the group ride leader's trail and route on the dark map: a light violet, 3:1 on every dark surface at its opacity; the light map's as they were", () => {
  const line = (dark: boolean, id: string) => (dotsLayers(dark) as Painted[]).find((l) => l.id === id)!.paint!;
  for (const surface of Object.values(darkSurfaces())) {
    const trail = contrastRatio(over(LEADER_LINE_DARK_MAP, TRAIL_OPACITY_DARK_MAP, surface), surface);
    assert.ok(trail >= FLOOR, `trail on ${surface}: ${trail.toFixed(2)}:1`);
    const route = contrastRatio(over(LEADER_LINE_DARK_MAP, line(true, LEADER_ROUTE_LAYER)["line-opacity"] as number, surface), surface);
    assert.ok(route >= FLOOR, `route on ${surface}: ${route.toFixed(2)}:1`);
  }
  assert.ok(contrastRatio(over(LEADER_RING, TRAIL_OPACITY, DARK_MAP.topSurface), DARK_MAP.topSurface) < FLOOR, "the premise: the deep violet vanishes");
  assert.equal(line(true, TRAIL_LAYER)["line-color"], LEADER_LINE_DARK_MAP);
  assert.equal(line(true, TRAIL_LAYER)["line-opacity"], TRAIL_OPACITY_DARK_MAP);
  assert.deepEqual(line(false, TRAIL_LAYER), { "line-color": LEADER_RING, "line-width": 5, "line-opacity": 0.55 });
  assert.deepEqual(line(false, LEADER_ROUTE_LAYER), { "line-color": LEADER_RING, "line-width": 3, "line-dasharray": [1.5, 1.5], "line-opacity": 0.85 });
  // The switch in place paints them where they are.
  const painted: Array<[string, string, unknown]> = [];
  setRideDotsFlavour({ hasImage: () => false, getLayer: (id: string) => (id === TRAIL_LAYER ? {} : undefined), updateImage: () => undefined, setPaintProperty: (id: string, name: string, value: unknown) => void painted.push([id, name, value]) }, 2, true);
  assert.deepEqual(painted, [
    [TRAIL_LAYER, "line-color", LEADER_LINE_DARK_MAP],
    [TRAIL_LAYER, "line-opacity", TRAIL_OPACITY_DARK_MAP],
  ]);
});

/** A CSS block's rules, by matching braces one level deep (a minified sheet's @media blocks are left out). */
function cssRules(body: string): Array<{ selectors: string[]; declarations: string }> {
  return [...body.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter((m) => !m[1].includes("@"))
    .map((m) => ({ selectors: m[1].replace(/\/\*[\s\S]*?\*\//g, "").split(",").map((s) => s.trim()).filter(Boolean), declarations: m[2] }));
}

/** The literal `color:` a rule sets, as written; null for inherit, a variable or none. */
function setColour(declarations: string): string | null {
  const value = /(?:^|[;\s])color:\s*([^;]+)/.exec(declarations)?.[1].trim().toLowerCase();
  return value && !/inherit|var\(|currentcolor/.test(value) ? value : null;
}

/** The same as #rrggbb, for an opaque colour (#rgb too); null otherwise. */
function textColour(declarations: string): string | null {
  const value = setColour(declarations);
  return value ? toHex(/^#[0-9a-f]{3}$/.test(value) ? value.replace(/[0-9a-f]/g, (c) => c + c) : value) : null;
}

/** An inverted grey, as `filter: invert(1) hue-rotate(180deg)` draws it (hue-rotate leaves a grey alone). */
const inverted = (hex: string) => `#${[1, 3, 5].map((i) => (255 - parseInt(hex.slice(i, i + 2), 16)).toString(16).padStart(2, "0")).join("")}`;

test("the map's own controls on the dark map: every word 4.5:1 or more on the dark pill, every icon 3:1, Help's open panel too", () => {
  // The owner, 2026-11-01, yes to darkening the zoom buttons, scale and credit pill; then the review: Help's words stayed
  // black on the dark pill. Each colour the light controls set (MapLibre's and ours) is set again on the dark map.
  const PILL = "#1f2937";
  const ours = readFileSync(new URL("./styles.css", import.meta.url), "utf8");
  const theirs = readFileSync(new URL("../node_modules/maplibre-gl/dist/maplibre-gl.css", import.meta.url), "utf8");
  const start = ours.indexOf("@media not (forced-colors: active) {");
  assert.ok(start >= 0);
  const dark = cssRules(ours.slice(start, ours.indexOf("\n}\n", start))).filter((r) => r.selectors.some((s) => s.startsWith(":root.map-dark")));
  const darkSelectors = new Set(dark.flatMap((r) => r.selectors));
  // Every light control rule that sets a colour of its own has its dark one.
  const lit = [...cssRules(theirs), ...cssRules(ours)].filter((r) => r.selectors.some((s) => /maplibregl-ctrl-(attrib|scale)/.test(s) && !s.startsWith(":root")) && setColour(r.declarations) !== null);
  assert.ok(lit.some((r) => r.selectors.includes(".maplibregl-ctrl-attrib .map-info")), "Help's panel is among them");
  for (const rule of lit) for (const selector of rule.selectors) assert.ok(darkSelectors.has(`:root.map-dark ${selector}`), `${selector} has no dark-map colour`);
  // And each dark one reads on the pill.
  const said = dark.map((r) => [r.selectors[0], textColour(r.declarations)] as const).filter((entry): entry is readonly [string, string] => entry[1] !== null);
  assert.ok(said.length >= 5, `${said.length} dark text colours`);
  for (const [selector, colour] of said) assert.ok(contrastRatio(colour, PILL) >= 4.5, `${selector}: ${colour} ${contrastRatio(colour, PILL).toFixed(2)}:1`);
  // Help's own "i", drawn in the dark rule's SVG.
  const helpIcon = /%23([0-9a-f]{6})%22%20viewBox/.exec(dark.find((r) => r.selectors[0].endsWith(".maplibregl-ctrl-attrib-button"))!.declarations)?.[1];
  assert.ok(helpIcon && contrastRatio(`#${helpIcon}`, PILL) >= 4.5);
  // The zoom and compass icons are MapLibre's dark grey, inverted.
  for (const name of ["zoom-in", "zoom-out", "compass"]) {
    const at = theirs.indexOf(`.maplibregl-ctrl-${name} .maplibregl-ctrl-icon{`);
    const fill = /fill%3D%22%23([0-9a-f]{3,6})%22/.exec(theirs.slice(at, at + 400))?.[1];
    assert.ok(fill, name);
    const icon = inverted(fill.length === 3 ? `#${fill.replace(/./g, (c) => c + c)}` : `#${fill}`);
    assert.ok(contrastRatio(icon, PILL) >= FLOOR, `${name}: ${icon} ${contrastRatio(icon, PILL).toFixed(2)}:1`);
  }
  assert.ok(dark.some((r) => /filter:\s*invert\(1\)/.test(r.declarations)));
});

test("route numbers in their shields: legible on each map's shield (7:1 or more) and quieter than the street names", () => {
  // The owner, 2026-11-04: "In dark mode all the route numbers are hard to see" ... "they aren't really that
  // important". The shields' fill, measured in the pinned sprites (scripts/fetch_basemap.sh ASSETS_COMMIT,
  // sprites/v4/<flavour>, generic_shield and US:I): white on the light map, black on the dark.
  const shieldFill = { light: "#ffffff", dark: "#000000" } as const;
  for (const flavour of ["light", "dark"] as const) {
    const shields = (basemapLayers(flavour, false) as Painted[]).find((l) => l.id === "roads_shields")!;
    const colour = shields.paint?.["text-color"] as string;
    const ratio = contrastRatio(colour, shieldFill[flavour]);
    assert.ok(ratio >= 7, `${flavour}: ${colour} on ${shieldFill[flavour]} is ${ratio.toFixed(2)}:1`);
    const street = flavour === "dark" ? contrastRatio(ROAD_LABEL.darkColor, ROAD_LABEL.darkHalo) : contrastRatio(ROAD_LABEL.color, ROAD_LABEL.halo);
    assert.ok(ratio < street, `${flavour}: the route number (${ratio.toFixed(2)}:1) is quieter than a street name (${street.toFixed(2)}:1)`);
  }
});

test("DC's plow status needs no dark-map paint: the white flakes are 3:1 on every dark surface, and their rim 3:1 on white", () => {
  assert.deepEqual(under("#ffffff"), []);
  assert.ok(contrastRatio(PLOW_FLAKE_RIM, "#ffffff") >= FLOOR);
  for (const id of plowLayerIds()) assert.ok(!(id in overlayDarkPaint()), id);
});

test("the protected lane's rails turn a light cyan-teal on the dark map, where the dark teal vanished (2026-12-15)", () => {
  const protectedColour = () =>
    (facilityLayers() as Array<{ id: string; paint: Record<string, unknown> }>).find((l) => l.id.includes("protected"))?.paint["line-color"];
  const rail = FACILITIES.find((f: { facility: string }) => f.facility === "protected") as { color: string; darkColor: string };
  assert.equal(protectedColour(), rail.color);
  setDarkMap(true);
  try {
    assert.equal(protectedColour(), rail.darkColor);
    assert.notEqual(rail.darkColor, rail.color);
  } finally {
    setDarkMap(false);
  }
});

test("switching the map dark or light while it is open repaints the protected lane's rails (setStressPalette)", () => {
  const set: Record<string, Record<string, unknown>> = {};
  const map = {
    getLayer: (id: string) => ({ id }),
    setPaintProperty: (id: string, name: string, value: unknown) => {
      (set[id] ??= {})[name] = value;
    },
    setLayoutProperty: () => {},
  };
  const rail = FACILITIES.find((f: { facility: string }) => f.facility === "protected") as { facility: string; color: string; darkColor: string };
  const id = facilityLayers().find((l: { id: string }) => l.id.includes("protected"))!.id;
  setDarkMap(true);
  try {
    setStressPalette(map as never);
    assert.equal(set[id]["line-color"], rail.darkColor);
  } finally {
    setDarkMap(false);
  }
  setStressPalette(map as never);
  assert.equal(set[id]["line-color"], rail.color);
});
