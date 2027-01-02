// Run with: npm test (from frontend/), or node --test frontend/src/stressStyle.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { massFilters, massLayers } from "./massStyle.js";
import {
  BASEMAP,
  BUSY_RAILS_MIN_ZOOM,
  drawPriority,
  FACILITY_PRIORITY,
  CALM_STREET_PRIORITY,
  stressLayers,
  stressCasingLayers,
  BUSY_MIN_TIER,
  CITY_LADDER,
  POPULAR_PRIORITY_MIN_CLASS,
  gapLayers,
  ringLayers,
  mtbTrailLayers,
  mtbOverviewLayers,
  mtbAreaLayers,
  MTB_AREA_SOURCE_ID,
  mtbLabelLayers,
  mtbSignLayers,
  trailLabelLayers,
  stressOverlayLayers,
  unpavedLayers,
  halfStepLayers,
  halfRingLayers,
  unknownSurfaceLayers,
  UNKNOWN_SURFACE_DASH,
  UNPAVED_DASH,
  facilityWidth,
  legend,
  FACILITIES,
  facilityLayers,
  farLayers,
  fadeOverlayLayer,
  spineLayers,
  CASING_EXTRA_PX,
  relativeLuminance,
  contrastRatio,
  stressFilters,
  BESIDE_ROAD_MIN_ZOOM,
  DEFAULT_PALETTE,
  FAINT,
  PALETTES,
  SOLID_MIN_ZOOM,
  ALLEY_MIN_ZOOM,
  paletteFrom,
  tiersFor,
  currentTiers,
  furthTiers,
  halfStep,
} from "./stressStyle.js";
import { outerAt } from "./testSupport/paintAt.ts";
import { DEFAULT_CONFLICTS } from "./testSupport/defaultConflicts.ts";
import * as spec from "@maplibre/maplibre-gl-style-spec";

// These tests assert the default palette's tiers, which is what the module
// starts with here (no address, no storage); the palette-switching tests are in
// lib/accessibilitySwitch.test.ts.
// The warm palette, the default until OWNER-DECISIONS 351, which these rules were tuned on; the
// default two-tone is held to them, and to the breaks the owner's colours make, in defaultPalette.test.ts.
const STRESS_TIERS = tiersFor("blended");
const FURTH_TIERS = STRESS_TIERS.filter((t) => t.tier <= 4);
/** The tiers the layers are built in by default: the two-tone palette (351). */
const DEFAULT_TIERS = tiersFor(DEFAULT_PALETTE);

/** Whether `layer` draws a feature with `properties`, as MapLibre decides it. */
function draws(layer, properties, zoom = 12) {
  const { filter } = spec.featureFilter(layer.filter, `layers[${layer.id}].filter`);
  return filter({ zoom }, { type: 2, properties, geometry: [] });
}

/** A paint expression's value for a feature with `properties`, at `zoom`. */
function paintValue(layer, name, properties, zoom = 12) {
  const value = layer.paint[name];
  if (value === undefined) return name === "line-opacity" ? 1 : undefined;
  if (typeof value === "number" || typeof value === "string") return value;
  const expression = spec.createExpression(value, `layers[${layer.id}].paint.${name}`, spec.latest.paint_line[name]);
  assert.equal(expression.result, "success", JSON.stringify(expression.value));
  const result = expression.value.evaluate({ zoom }, { type: 2, properties, geometry: [] });
  // A colour comes back as channels 0-1; the palettes are written as "#rrggbb".
  return result && typeof result.r === "number" && result.a === 1
    ? `#${[result.r, result.g, result.b].map((n) => Math.round(n * 255).toString(16).padStart(2, "0")).join("")}`
    : result;
}

/** The tiers' own layers. */
const tierLayers = (layers) => layers;

test("every stress tier is distinguishable without colour", () => {
  // The accessibility rule, and also what makes the overlay readable on the
  // black-and-white sheet a marshal carries.
  const dashes = STRESS_TIERS.map((t) => JSON.stringify(t.dash));
  assert.equal(new Set(dashes).size, STRESS_TIERS.length, "dash patterns must be unique");
});

test("every stress tier carries a label", () => {
  for (const tier of STRESS_TIERS) {
    assert.ok(tier.label.length > 0, `tier ${tier.tier} has no label`);
    assert.ok(tier.short.length > 0, `tier ${tier.tier} has no short label`);
  }
});

test("luminance is computed from the colour and falls monotonically with stress", () => {
  // Computed from the colour rather than from a number typed beside it. The
  // earlier version compared a hand-written `lightness` field, so setting LTS4
  // to pure black left the test green while the printed overlay became
  // meaningless.
  const luminance = FURTH_TIERS.map((t) => relativeLuminance(t.color));
  for (let i = 1; i < luminance.length; i += 1) {
    assert.ok(
      luminance[i] < luminance[i - 1],
      `tier ${i + 1} must be darker than tier ${i} in greyscale`,
    );
  }
});

test("adjacent tiers are separable in greyscale, not merely ordered", () => {
  // Monotonic is not enough: four tiers one grey level apart are ordered and
  // unreadable. 1.4:1 between neighbours keeps them apart on a photocopy -
  // but for LTS 2 and 3 since the owner's amber (OWNER-DECISIONS 74): an amber
  // 1.4:1 from LTS 2's green is brown. Their dashes (long, even) differ.
  for (let i = 1; i < FURTH_TIERS.length; i += 1) {
    const ratio = contrastRatio(FURTH_TIERS[i].color, FURTH_TIERS[i - 1].color);
    const floor = FURTH_TIERS[i].tier === 3 ? 1.15 : 1.4;
    assert.ok(ratio >= floor, `tiers ${i} and ${i + 1} are ${ratio.toFixed(2)}:1 apart`);
  }
  assert.notDeepEqual(FURTH_TIERS[1].dash, FURTH_TIERS[2].dash);
});

test("every tier is legible against the map background", () => {
  // The contrast check PLAN.md requires of CI, which previously existed nowhere.
  for (const tier of STRESS_TIERS) {
    const ratio = contrastRatio(tier.color, "#f5f3ef");
    assert.ok(ratio >= 1.5, `tier ${tier.tier} is ${ratio.toFixed(2)}:1 on the basemap`);
  }
});

test("tiers cover exactly the Furth scale, and legal-but-avoid above it", () => {
  assert.deepEqual(
    STRESS_TIERS.map((t) => t.tier),
    [1, 2, 3, 4, 5],
  );
  assert.deepEqual(
    FURTH_TIERS.map((t) => t.tier),
    [1, 2, 3, 4],
  );
});

test("legal-but-avoid stands apart from every Furth tier", () => {
  const avoid = STRESS_TIERS.find((t) => t.tier === 5);
  for (const tier of FURTH_TIERS) {
    assert.ok(avoid.width > tier.width, `wider than ${tier.short}`);
    assert.ok(contrastRatio(avoid.color, tier.color) >= 1.4 || relativeLuminance(avoid.color) > 0.05, tier.short);
  }
  assert.ok(avoid.dash.length > 2, "a dash-dot pattern, unlike the Furth tiers' dashes");
  assert.match(avoid.label, /avoid/i);
});

test("one layer per tier, each filtered to its own tier", () => {
  const layers = tierLayers(stressLayers());
  assert.equal(layers.length, STRESS_TIERS.length);
  layers.forEach((layer, i) => {
    for (const tier of STRESS_TIERS) {
      assert.equal(draws(layer, { tier: tier.tier }), tier.tier === STRESS_TIERS[i].tier, `${layer.id} and LTS ${tier.tier}`);
    }
  });
});

test("the layers read the shared contract's tile layer and property", () => {
  // SHARED API CONTRACT: /tiles/stress/{z}/{x}/{y}.pbf carries one layer named
  // "stress" whose features have a "tier" property. A layer or property name
  // the tiles do not carry draws nothing and raises nothing.
  for (const layer of tierLayers(stressLayers("stress-src"))) {
    assert.equal(layer.source, "stress-src");
    assert.equal(layer["source-layer"], "stress");
    assert.ok(JSON.stringify(layer.filter).includes('["get","tier"]'));
    assert.equal(draws(layer, {}), false, "a feature with no tier is drawn by no tier's layer");
  }
});

test("the basemap is served from our own disk", () => {
  // No third party sees which routes are being looked at, which matters when
  // some of them are for unpermitted rides.
  assert.ok(BASEMAP.url.startsWith("pmtiles://"));
  assert.ok(!BASEMAP.url.includes("http"));
  // The path Caddy serves the archive at (docs/OPERATIONS.md, "The base map").
  assert.equal(BASEMAP.url, "pmtiles://" + BASEMAP.path);
  assert.equal(BASEMAP.path, "/basemap/region.pmtiles");
});

test("attribution names OpenStreetMap and the basemap", () => {
  // The credit follows the renderer, so anything drawn from this basemap
  // carries it - thumbnails and share cards included.
  assert.match(BASEMAP.attribution, /OpenStreetMap/);
  assert.match(BASEMAP.attribution, /Protomaps/);
});

test("the legend carries what colour alone cannot", () => {
  for (const entry of legend()) {
    assert.ok(entry.label && entry.dash !== undefined, "a solid line is dash: null, a dash is an array");
  }
});

test("each tier has a casing layer drawn wider, in its own casing colour, on the same features", () => {
  const casings = tierLayers(stressCasingLayers("stress-src"));
  const tiers = tierLayers(stressLayers("stress-src"));
  assert.equal(casings.length, tiers.length);
  casings.forEach((casing, i) => {
    assert.deepEqual(casing.filter, tiers[i].filter);
    assert.equal(casing["source-layer"], tiers[i]["source-layer"]);
    const f = { tier: DEFAULT_TIERS[i].tier };
    assert.equal(paintValue(casing, "line-color", f, 14), DEFAULT_TIERS[i].casing);
    assert.notEqual(paintValue(casing, "line-color", f, 14), DEFAULT_TIERS[i].color);
    for (const zoom of [14, 16]) {
      assert.ok(outerAt(casing, f, zoom) > paintValue(tiers[i], "line-width", f, zoom));
    }
    // Where the line is faint (z12-13 for the busy tiers) the casing is a ring around it, not a band under it:
    // as wide outside as the band would be, and no gap anywhere else.
    // Since 2026-12-24 a busy tier's is a ring at every zoom, tucked under its line, its gap layer filling the dashes.
    assert.equal(paintValue(casing, "line-gap-width", f, 14), f.tier >= 3 ? DEFAULT_TIERS[i].width - 1 : 0);
    assert.equal(casing.paint["line-dasharray"], undefined, "a casing is solid");
  });
  assert.equal(new Set([...casings, ...tiers].map((l) => l.id)).size, casings.length * 2);
});

test("a casing shows at least a pixel on each side of its tier", () => {
  // The 3:1 figures in stressContrast.test.ts assume a visible halo; a casing
  // a tenth of a pixel wider is a casing in name only.
  const tiers = tierLayers(stressLayers());
  tierLayers(stressCasingLayers()).forEach((casing, i) => {
    const f = { tier: STRESS_TIERS[i].tier };
    const extra = outerAt(casing, f, 14) - paintValue(tiers[i], "line-width", f, 14);
    assert.ok(extra >= 2, `LTS ${i + 1}'s casing is only ${extra} px wider`);
  });
});

test("a casing is a halo, not a band: no wider on the two sides together than its tier's own line", () => {
  // A casing wider than the line it frames swallows the streets beside it at
  // the zooms the overlay is read at, and the tier becomes a stripe on a band.
  const tiers = tierLayers(stressLayers());
  tierLayers(stressCasingLayers()).forEach((casing, i) => {
    const f = { tier: STRESS_TIERS[i].tier };
    const line = paintValue(tiers[i], "line-width", f, 14);
    const extra = outerAt(casing, f, 14) - line;
    assert.ok(extra <= line, `LTS ${i + 1}'s casing is ${extra} px wider than a ${line} px line`);
  });
});

test("the overlay is added casings first: every casing under every tier", () => {
  const ids = stressOverlayLayers("s").map((l) => l.id);
  const tiers = stressLayers("s").map((l) => l.id);
  const casings = stressCasingLayers("s").map((l) => l.id);
  const calmRails = facilityLayers("s").map((l) => l.id);
  const busyRails = facilityLayers("s", undefined, undefined, true).map((l) => l.id);
  const rails = [...busyRails, ...calmRails];
  const marks = unpavedLayers("s").map((l) => l.id);
  const halves = halfStepLayers("s").map((l) => l.id);
  const gaps = gapLayers("s").map((l) => l.id);
  const unknown = unknownSurfaceLayers("s").map((l) => l.id);
  // The zoomed-out look (2026-12-27), over the lines it stands in for: edges, lines, protected lanes, then the main paths on top.
  const far = farLayers("s").map((l) => l.id);
  assert.deepEqual(far, ["stress-casing-far", "stress-far", "facility-protected-far", "facility-path-far"]);
  assert.deepEqual(ids.slice(ids.indexOf(far[0]), ids.indexOf("trail-name")), [...far, "facility-spines"]);
  assert.deepEqual(unknown, ["stress-unknown-casing", "stress-unknown"], "the surface-unknown trail's edge, then its line (OWNER-DECISIONS 376)");
  assert.deepEqual(gaps, ["stress-gap-2", "stress-gap-3", "stress-gap-4", "stress-gap-5"], "LTS 2's own gap colour (OWNER-DECISIONS 356), and what fills a busy road's ring of an edge (2026-12-24)");
  const rings = [...ringLayers("s"), ...halfRingLayers("s")].map((l) => l.id);
  assert.deepEqual(rings, ["stress-ring-3", "stress-ring-5", "stress-half-ring-1", "stress-half-ring-2", "stress-half-ring-3", "stress-half-ring-4"], "two-tone LTS 3's ring (OWNER-DECISIONS 371) and Avoid's, and each half step's (2026-10-31)");
  const mass = massLayers("s").map((l) => l.id);
  const mtb = mtbTrailLayers("s").map((l) => l.id);
  assert.deepEqual(
    mtb,
    ["mtb-trail-casing", "mtb-level-casing-1", "mtb-level-casing-2", "mtb-level-casing-3", "mtb-level-casing-4", "mtb-trail", "mtb-level-1", "mtb-level-2", "mtb-level-3", "mtb-level-4"],
    "every white edge (the unrated trails', then each level's; v0.6.0), then the unrated trails' line (OWNER-DECISIONS 452a) and each level's line (456)",
  );
  // The whole mountain-bike layer under every routable line, and its names (2026-10-10) over them, under the
  // Mass Ride's. No popular corridors' band (the owner, 2026-10-23: "The blue just makes things look busy").
  assert.ok(!ids.some((id) => id.startsWith("popular")));
  assert.deepEqual(ids.slice(0, mtb.length), mtb);
  const names = mtbLabelLayers("s").map((l) => l.id);
  assert.deepEqual(names, ["mtb-trail-label"]);
  assert.deepEqual(ids.slice(-mass.length - 1, -mass.length), names);
  // The trail signs (v0.45.0) just under the names.
  const signs = mtbSignLayers("s").map((l) => l.id);
  assert.deepEqual(signs, ["mtb-trail-signs"]);
  assert.deepEqual(ids.slice(-mass.length - 2, -mass.length - 1), signs);
  // The trail areas' badges (2026-12-20, z7-11) just under the signs.
  const areas = mtbAreaLayers("s").map((l) => l.id);
  assert.deepEqual(areas, ["mtb-trail-areas"]);
  assert.deepEqual(ids.slice(-mass.length - 3, -mass.length - 2), areas);
  // The major trails' names (2026-10-21) over every line, under the mountain-bike signs and names.
  const trailNames = trailLabelLayers("s").map((l) => l.id);
  assert.deepEqual(trailNames, ["trail-name"]);
  assert.deepEqual(ids.slice(-mass.length - 4, -mass.length - 3), trailNames);
  const overview = mtbOverviewLayers("s").map((l) => l.id);
  assert.deepEqual(ids.slice(mtb.length, mtb.length + 1), overview, "Mountain Bike's zoomed-out line (2026-10-28), over the trail layer's and under every routable line");
  assert.deepEqual([...ids].sort(), [...mtb, ...overview, ...rings, ...rails, ...tiers, ...casings, ...gaps, ...unknown, ...marks, ...halves, ...far, "facility-spines", ...trailNames, ...areas, ...signs, ...names, ...mass].sort(), "each layer once");
  // A half step's outline under its dash, both over every tier line (458).
  for (let tier = 1; tier <= 4; tier++) assert.ok(ids.indexOf(`stress-half-outline-${tier}`) < ids.indexOf(`stress-half-${tier}`));
  // The mountain-bike layer under everything, so every routable line draws over it.
  assert.equal(ids[0], "mtb-trail-casing", "the mountain-bike trails' white edges under every line");
  assert.ok(ids.indexOf("stress-unknown-casing") < ids.indexOf("stress-unknown"), "the edge under its line");
  assert.ok(Math.max(...casings.map((c) => ids.indexOf(c))) < ids.indexOf("stress-unknown-casing"), "after every casing");
  // The Mass Ride's layers (massStyle.js) are drawn over every stress layer, in their own order.
  assert.deepEqual(ids.slice(-mass.length), mass);
  // The rings under everything, the half steps' too (the review of #780: a 3.5 ring hid the painted lane), so a rail still shows over them.
  assert.ok(Math.max(...rings.map((r) => ids.indexOf(r))) < Math.min(...rails.map((r) => ids.indexOf(r))));
  // The gap line lies over its casing and under its dashes.
  assert.ok(ids.indexOf("stress-casing-2") < ids.indexOf("stress-gap-2") && ids.indexOf("stress-gap-2") < ids.indexOf("stress-2"));
  casings.forEach((casing, i) => assert.ok(ids.indexOf(casing) < ids.indexOf(tiers[i]), `${casing} is drawn over its tier`));
  // The drawing priority (2026-10-21): the busy tiers (LTS 3, 4, Avoid) whole, then the calm ones (LTS 1-2) whole
  // over them. Within each group, every rail under every casing under every line.
  const at = (list) => list.map((id) => ids.indexOf(id));
  const tierOf = (id) => Number(id.at(-1));
  for (const [name, busy] of [["busy", true], ["calm", false]]) {
    const mine = (list) => list.filter((id) => (tierOf(id) >= 3) === busy);
    const groupRails = busy ? busyRails : calmRails;
    assert.ok(Math.max(...at(groupRails)) < Math.min(...at(mine(casings))), `${name}: rails under every casing`);
    assert.ok(Math.max(...at(mine(casings))) < Math.min(...at(mine(tiers))), `${name}: every casing under every line`);
    assert.ok(Math.min(...at(mine(marks))) > Math.max(...at(mine(tiers))), `${name}: the surface mark over every line`);
    assert.ok(Math.min(...at(mine(halves))) > Math.max(...at(mine(tiers))), `${name}: the half-step dashes over every line`);
  }
  const busyIds = [...busyRails, ...casings, ...tiers, ...marks, ...halves].filter((id) => busyRails.includes(id) || tierOf(id) >= 3);
  const calmIds = [...calmRails, ...casings, ...tiers, ...marks, ...halves].filter((id) => calmRails.includes(id) || tierOf(id) < 3);
  assert.ok(Math.max(...at(busyIds)) < Math.min(...at(calmIds)), "every busy road's layer under every calm way's: a path is not cut by the road it crosses");
  // Every stress-map layer reads the source it is given; the Mass Ride layers read their own tiles (core/mass_tiles.py), and the hazards' rails their own GeoJSON (part 3);
  // the trail areas' badges their own GeoJSON too (lib/mtbAreas.ts).
  const own = (id) => (id === MTB_AREA_SOURCE_ID ? MTB_AREA_SOURCE_ID : mass.includes(id) ? (id.startsWith("mass-hazard-") ? "mass-hazards" : "mass") : "s");
  for (const layer of stressOverlayLayers("s")) assert.equal(layer.source, own(layer.id));
});

test("the ring (OWNER-DECISIONS 371) is drawn on paved and unknown-surface roads only, never on an unpaved one", () => {
  for (const layer of ringLayers("s")) {
    const tier = Number(layer.id.split("-").pop());
    assert.equal(draws(layer, { tier }), true, `${layer.id} on an unknown surface`);
    assert.equal(draws(layer, { tier, unpaved: false }), true, `${layer.id} paved`);
    assert.equal(draws(layer, { tier, unpaved: true }), false, `${layer.id} unpaved: the brown ramp has its own casing`);
  }
});

test("the bike facilities are the owner's three, and sharrows are not one of them", () => {
  assert.deepEqual(
    FACILITIES.map((f) => f.facility),
    ["path", "protected", "lane"],
  );
  for (const f of FACILITIES) assert.ok(f.label.length > 0 && f.short.length > 0);
});

test("each facility is told apart from the others without colour, and the stronger read bolder", () => {
  const cues = FACILITIES.map((f) => JSON.stringify([f.rail, f.dash]));
  assert.equal(new Set(cues).size, FACILITIES.length);
  const [path, protectedLane, lane] = FACILITIES;
  // Bolder is more ink - the rail's width times the share of it drawn - not a wider rail: a path's
  // solid 2.5 px outweighs a protected lane's 4 px blocks (half drawn), and paint is far the least
  // (OWNER-DECISIONS 290: the path rail is no longer the heaviest line).
  const duty = (f) => (f.dash ? f.dash[0] / (f.dash[0] + f.dash[1]) : 1);
  const ink = (f) => f.rail * duty(f);
  assert.ok(ink(path) >= ink(protectedLane) && ink(protectedLane) > 4 * ink(lane), `${ink(path)} ${ink(protectedLane)} ${ink(lane)}`);
  assert.ok(protectedLane.rail > lane.rail && path.rail > lane.rail);
  assert.equal(path.dash, null, "an off-road path's rails are unbroken");
});

test("each facility layer reads the tile's facility property and shows beyond the casing", () => {
  const layers = facilityLayers("s");
  layers.forEach((layer) => {
    const i = FACILITIES.findIndex((f) => `facility-${f.facility}` === layer.id);
    for (const f of FACILITIES) {
      assert.equal(draws(layer, { tier: 1, facility: f.facility }), f === FACILITIES[i], `${layer.id} and ${f.facility}`);
    }
    assert.equal(draws(layer, { tier: 1, facility: "none" }), false);
    assert.equal(layer["source-layer"], "stress");
    for (const tier of STRESS_TIERS) {
      const w = paintValue(layer, "line-width", { tier: tier.tier, facility: FACILITIES[i].facility });
      assert.ok(w >= tier.width + CASING_EXTRA_PX + 2, `${layer.id} at LTS ${tier.tier} hides under the casing`);
    }
    assert.ok(paintValue(layer, "line-width", { tier: 9 }) > 0, "a tier the style does not know still gets rails");
  });
});

test("the facility colours are legible on the base map and not the route's blue", () => {
  for (const f of FACILITIES) {
    assert.ok(contrastRatio(f.color, "#f5f3ef") >= 3, `${f.facility} is under 3:1 on the base map`);
    assert.notEqual(f.color.toLowerCase(), "#1d4ed8");
  }
});

test("the contrast maths is WCAG 2's, against its published anchors", () => {
  assert.ok(Math.abs(relativeLuminance("#00ff00") - 0.7152) < 1e-4);
  assert.ok(Math.abs(relativeLuminance("#ff0000") - 0.2126) < 1e-4);
  assert.ok(Math.abs(relativeLuminance("#0000ff") - 0.0722) < 1e-4);
  assert.equal(relativeLuminance("#000000"), 0);
  assert.ok(Math.abs(relativeLuminance("#ffffff") - 1) < 1e-9);
  assert.ok(Math.abs(contrastRatio("#ffffff", "#000000") - 21) < 1e-9);
  assert.ok(Math.abs(contrastRatio("#000000", "#ffffff") - 21) < 1e-9, "the order of the two colours does not matter");
  // #767676 on white is the well-known 4.54:1, the lightest grey that passes AA.
  assert.ok(Math.abs(contrastRatio("#767676", "#ffffff") - 4.54) < 0.01);
  // The linear segment below 0.04045: #0a0a0a is 10/255/12.92.
  assert.ok(Math.abs(relativeLuminance("#0a0a0a") - 10 / 255 / 12.92) < 1e-9);
});

test("each facility layer draws its own dash, or none", () => {
  // The dash is the only thing that tells a path from a protected lane on the
  // map: both are bold violet (mutation review, round 1).
  facilityLayers("s").forEach((layer) => {
    const facility = FACILITIES.find((f) => `facility-${f.facility}` === layer.id);
    const dash = layer.paint["line-dasharray"];
    // From z12 the facility's own dashes (a zoomed-out step ends on them: ZOOMED_OUT_FACILITY_DASH).
    assert.deepEqual(Array.isArray(dash) && dash[0] === "step" ? dash.at(-1)[1] : dash, facility.dash ?? undefined);
  });
});

test("an unknown tier's rails still show beyond the casing", () => {
  for (const layer of facilityLayers("s")) {
    const width = layer.paint["line-width"];
    // The full-width branch of the zoom step (from z12), then its match's fallback.
    assert.ok(width.at(-1).at(-1) >= STRESS_TIERS[0].width + CASING_EXTRA_PX + 2);
  }
});

// The owner, 2026-09-29: "One note: Car-free roads should be regarded the same
// as an off-road path on a map." and, for the weekend closures, "Path on
// weekends only" (OWNER-DECISIONS 67).
function drawnBy(when, properties) {
  return stressOverlayLayers("stress", when)
    .filter((layer) => shownAt(layer, 14) && draws(layer, properties))
    .map((layer) => layer.id)
    .sort();
}

/** Whether a layer's own zooms cover this one (the zoomed-out look ends at FAR_MAX_ZOOM, 2026-12-27; farLook.test.ts holds it). */
const shownAt = (layer, zoom) => zoom >= (layer.minzoom ?? 0) && zoom < (layer.maxzoom ?? 24);

// A path of known (paved) surface: the surface-unknown one is drawn as its own (OWNER-DECISIONS 376).
const ASPATH = ["facility-path", "stress-1", "stress-casing-1"];

test("a road closed to cars for good draws as an off-road path in every ride time", () => {
  // The tiles carry it as a path already (routemaker.facility, the rebuild).
  const beachDrive = { tier: 1, facility: "path", trail: false };
  const trail = { tier: 1, facility: "path", trail: true, unpaved: false };
  for (const when of ["weekend", "weekday_rush", "weekday_offpeak"]) {
    assert.deepEqual(drawnBy(when, beachDrive), ASPATH);
    assert.deepEqual(drawnBy(when, beachDrive), drawnBy(when, trail));
  }
});

test("a road closed on weekends is a path on weekends and its own road otherwise", () => {
  const sligo = { tier: 3, facility: "none", car_free: "weekend" };
  assert.deepEqual(drawnBy("weekend", sligo), ASPATH);
  assert.deepEqual(drawnBy("weekday_offpeak", sligo), ["stress-3", "stress-casing-3", "stress-gap-3", "stress-ring-3"]);
  assert.deepEqual(drawnBy("weekday_rush", sligo), ["stress-3", "stress-casing-3", "stress-gap-3", "stress-ring-3"]);
  const withLane = { tier: 2, facility: "lane", car_free: "weekend" };
  assert.deepEqual(drawnBy("weekday_offpeak", withLane), ["facility-lane", "stress-2", "stress-casing-2", "stress-gap-2"]);
  assert.deepEqual(drawnBy("weekend", withLane), ASPATH);
});

test("a road closed to cars now has no half step, even one whose own tier is 1 (review CH-5)", () => {
  const halves = (when, properties) =>
    halfStepLayers("stress", when)
      .filter((layer) => draws(layer, properties))
      .map((layer) => layer.id)
      .sort();
  const road = { tier: 1, half: true, facility: "none", car_free: "weekend" };
  assert.deepEqual(halves("weekend", road), [], "closed to cars: a path at 1, as the router has it");
  assert.deepEqual(halves("weekday_offpeak", road), ["stress-half-1", "stress-half-outline-1"]);
  assert.deepEqual(halves("weekend", { ...road, tier: 3 }), []);
});

test("zoomed out, such a road is drawn only in the ride times it is closed in", () => {
  const sligo = { tier: 3, facility: "none", car_free_only: "weekend" };
  assert.deepEqual(drawnBy("weekend", sligo), ASPATH);
  assert.deepEqual(drawnBy("weekday_offpeak", sligo), []);
  const clark = { tier: 2, facility: "none", car_free_only: "weekday_rush" };
  assert.deepEqual(drawnBy("weekday_rush", clark), ASPATH);
  assert.deepEqual(drawnBy("weekend", clark), []);
  const both = { tier: 3, facility: "none", car_free_only: "weekday_rush,weekend" };
  assert.deepEqual(drawnBy("weekend", both), ASPATH);
  assert.deepEqual(drawnBy("weekday_offpeak", both), []);
});

test("a path's rails are a path's width when a closure makes a road one", () => {
  const [path] = facilityLayers("stress", "weekend");
  const tier1 = paintValue(path, "line-width", { tier: 1, facility: "path" });
  assert.equal(paintValue(path, "line-width", { tier: 4, facility: "none", car_free: "weekend" }), tier1);
});

test("stressFilters covers every overlay layer, and a style with them validates", () => {
  const filters = stressFilters("weekend");
  // The Mass Ride's layers have their own filters (massStyle.js, massFilters), which do not follow the ride time.
  assert.deepEqual([...Object.keys(filters), ...Object.keys(massFilters())].sort(), stressOverlayLayers("stress").map((l) => l.id).sort());
  const style = {
    version: 8,
    sources: {
      stress: { type: "vector", tiles: ["https://example.test/{z}/{x}/{y}.pbf"] },
      // The Mass Ride layers' own tiles (core/mass_tiles.py).
      mass: { type: "vector", tiles: ["https://example.test/mass/{z}/{x}/{y}.pbf"] },
      // The approved rider-marked hazards (massStyle.js hazardLayers): a GeoJSON source of their own.
      "mass-hazards": { type: "geojson", data: { type: "FeatureCollection", features: [] } },
      // The trail areas' badges (lib/mtbAreas.ts).
      [MTB_AREA_SOURCE_ID]: { type: "geojson", data: { type: "FeatureCollection", features: [] } },
    },
    layers: stressOverlayLayers("stress", "weekday_rush"),
  };
  assert.deepEqual(spec.validateStyleMin(style), []);
});

// The owner, 2026-09-29 (OWNER-DECISIONS 73, 76, 77, 78, 80).
function drawnAtZoom(properties, zoom) {
  const out = {};
  for (const layer of stressOverlayLayers("stress")) {
    if (!shownAt(layer, zoom) || !draws(layer, properties, zoom)) continue;
    const opacity = paintValue(layer, "line-opacity", properties, zoom);
    if (opacity > 0) out[layer.id] = { opacity, width: paintValue(layer, "line-width", properties, zoom) };
  }
  return out;
}

test("the overlay has no layer for a road a bicycle may not use: the base map shows it; Avoid keeps its colour", () => {
  // "You can just leave the public roads where bikes aren't allowed as
  // unmarked, using the base map" (OWNER-DECISIONS 89): such roads are not in
  // the tiles, and no layer waits for them.
  assert.ok(stressOverlayLayers("stress").every((l) => !/barred|expressway/.test(l.id)));
  const us340 = { tier: 5 };
  assert.deepEqual(Object.keys(drawnAtZoom(us340, 14)).sort(), ["stress-5", "stress-casing-5", "stress-gap-5", "stress-ring-5"]);
});

test("busy roads are faint at z12-13 and solid from z14; quiet streets and paths are never faint", () => {
  // "Show them faintly" (76), then "Make solid at 14" (77).
  assert.equal(SOLID_MIN_ZOOM, 14);
  for (const tier of [3, 4, 5]) {
    // A street in a city grid that is a top corridor: a plain one is fainter still zoomed out (2026-12-27).
    const f = { tier, popular: 3 };
    const faint = drawnAtZoom(f, 12)[`stress-${tier}`];
    const solid = drawnAtZoom(f, 14)[`stress-${tier}`];
    const shape = STRESS_TIERS.find((t) => t.tier === tier);
    assert.equal(faint.opacity, FAINT.opacity);
    assert.ok(Math.abs(faint.width - shape.width * FAINT.widthScale) < 1e-9);
    assert.equal(drawnAtZoom(f, 13)[`stress-${tier}`].opacity, FAINT.opacity);
    assert.deepEqual(solid, { opacity: 1, width: shape.width });
    // Closer in it grows (ZOOMED_OUT_WIDTHS, 2026-12-24).
    assert.deepEqual(drawnAtZoom(f, 16)[`stress-${tier}`], { opacity: 1, width: shape.width * 1.25 });
  }
  for (const properties of [{ tier: 1 }, { tier: 2 }, { tier: 1, facility: "path", trail: true }]) {
    for (const zoom of [10, 12, 14]) {
      for (const [id, line] of Object.entries(drawnAtZoom(properties, zoom))) assert.equal(line.opacity, 1, id);
    }
  }
});

test("a busy road beside a separately mapped bike lane is hidden until z15 and then faint for good", () => {
  // "hide it until zoom 15-16. The bike lane should show up as the main." (73)
  // and "Keep it faint if it parallels a protected bike path." (78)
  assert.equal(BESIDE_ROAD_MIN_ZOOM, 15);
  for (const tier of [3, 4, 5]) {
    const f = { tier, separate_bikeway: true };
    for (const zoom of [12, 13, 14]) assert.deepEqual(drawnAtZoom(f, zoom), {}, `z${zoom}`);
    for (const zoom of [15, 16, 18]) assert.equal(drawnAtZoom(f, zoom)[`stress-${tier}`].opacity, FAINT.opacity, `z${zoom}`);
  }
  // The cycle track beside it, a trail of its own, is drawn full at every zoom.
  const track = { tier: 1, facility: "protected", trail: true, unpaved: false };
  for (const zoom of [10, 12, 14]) {
    const lines = drawnAtZoom(track, zoom);
    // One solid line zoomed out (2026-12-27), its rails and level closer in.
    assert.deepEqual(Object.keys(lines).sort(), zoom < 13.5 ? ["facility-protected-far"] : ["facility-protected", "stress-1", "stress-casing-1"]);
    for (const line of Object.values(lines)) assert.equal(line.opacity, 1);
  }
});

test("Avoid is told from LTS 4 at a glance, faint or solid, in every palette", () => {
  for (const palette of Object.keys(PALETTES)) {
    const tiers = tiersFor(palette);
    const [lts4, avoid] = [tiers[3], tiers[4]];
    assert.notDeepEqual(avoid.dash, lts4.dash);
    assert.ok(avoid.width > lts4.width);
    // The colour-blind-friendly palette's pair is held to a CIEDE2000 floor
    // under every vision instead (stressContrast.test.ts): its LTS 4 is a dark
    // red a protanope sees as near-black, which a luminance ratio of 1.8 would
    // have meant a brighter red that crowds LTS 3.
    const floor = palette === "cvd" ? 1.4 : 1.8;
    // The default's red LTS 4 and magenta Avoid (2026-10-31) are reported, not held: their edges differ instead.
    if (palette === DEFAULT_PALETTE && DEFAULT_CONFLICTS.avoidLts4GreyUnderFloor) {
      assert.ok(contrastRatio(avoid.color, lts4.color) < floor);
      assert.ok(contrastRatio(avoid.casing, lts4.casing) >= 3, "the edges are 3:1 apart");
      assert.ok(avoid.ring && !lts4.ring, "and Avoid alone is ringed");
      continue;
    }
    assert.ok(contrastRatio(avoid.color, lts4.color) >= floor, `${palette}: ${contrastRatio(avoid.color, lts4.color).toFixed(2)}:1`);
  }
});

test("the colours are in one place: LTS 1 and 2 as they were, two readings of the owner's for 3-5", () => {
  // "I like LTS 1 and 2. Maybe yellow and orange for LTS 3, orange and red for
  // LTS 4, and red and black for Avoid." (74)
  const { blended, twotone } = PALETTES;
  for (const palette of [blended, twotone]) {
    // LTS 1's edge is a softer dark green since OWNER-DECISIONS 357 (#17301f before). Two-tone's LTS 1 is a
    // pale aqua since 2026-12-15 (a beta tester: LTS 1 and 1.5 were too similar), the warm palette's as it was.
    assert.deepEqual(palette[1], { color: palette === twotone ? "#b3e6e0" : "#9ed3ac", casing: "#2f5d47" });
    // LTS 2's edge is a slate blue and its gaps a steel blue since OWNER-DECISIONS 356 ("a blue instead of black").
    assert.deepEqual(palette[2], { color: "#57a06c", casing: "#1a2638", gap: "#7a8fa3" });
    assert.deepEqual(Object.keys(palette).sort(), ["1", "2", "3", "4", "5"]);
  }
  // Two-tone: the first colour the line, the second its casing.
  // 371: the yellow a shade lighter (#f2c21b before).
  assert.deepEqual([twotone[3].color, twotone[3].casing], ["#f3c81a", "#f28c28"]);
  // 2026-10-31: "today's orange should be 3.5 with 4 at some sort of red and 4.5 darkred"; Avoid the
  // route's magenta. LTS 4's near-black red edge keeps LTS 3's gaps no harsher than LTS 4's (292).
  assert.deepEqual([twotone[4].color, twotone[4].casing], ["#e3261c", "#560a0e"]);
  assert.deepEqual([twotone[5].color, twotone[5].casing], ["#d6008f", "#ffffff"]);
  assert.equal(DEFAULT_PALETTE, "twotone");
  assert.equal(paletteFrom("?palette=twotone"), "twotone");
  assert.equal(paletteFrom("?x=1&palette=blended"), "blended");
  assert.equal(paletteFrom("?palette=__proto__"), DEFAULT_PALETTE);
  assert.equal(paletteFrom(""), DEFAULT_PALETTE);
  assert.deepEqual(currentTiers(), tiersFor(DEFAULT_PALETTE));
  assert.deepEqual(furthTiers(), tiersFor(DEFAULT_PALETTE).filter((t) => t.tier <= 4));
});

// Machado, Oliveira and Fernandes (2009), deuteranopia at full severity, on
// linear RGB: what a deuteranope sees of a colour.
function deuteranopia(hex) {
  const lin = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  const m = [
    [0.367322, 0.860646, -0.227968],
    [0.280085, 0.672501, 0.047413],
    [-0.01182, 0.04294, 0.968881],
  ];
  const out = m.map((row) => Math.max(0, Math.min(1, row[0] * lin[0] + row[1] * lin[1] + row[2] * lin[2])));
  const srgb = out.map((v) => (v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055));
  return "#" + srgb.map((v) => Math.round(v * 255).toString(16).padStart(2, "0")).join("");
}

test("for a deuteranope the default palette's tiers stay apart", () => {
  // Measured, 2026-09-29: seen through the simulation, LTS 2's green and LTS 3's
  // amber are one olive (1.03:1), told apart only by their dashes (and they
  // share a screen only from z14, LTS 3 being the faint background at z12-13);
  // every other neighbour is 1.4:1 or more apart in luminance.
  const seen = STRESS_TIERS.map((t) => deuteranopia(t.color));
  for (let i = 1; i < seen.length; i += 1) {
    const ratio = contrastRatio(seen[i], seen[i - 1]);
    if (i === 2) {
      assert.notDeepEqual(STRESS_TIERS[1].dash, STRESS_TIERS[2].dash);
      continue;
    }
    assert.ok(ratio >= 1.4, `${STRESS_TIERS[i - 1].short} and ${STRESS_TIERS[i].short}: ${ratio.toFixed(2)}:1`);
  }
});

test("an alley is not drawn below z16 and is faint from it; a tier-5 road keeps the Avoid colour", () => {
  // "Cut down on showing them, and only use them if nessicary." (OWNER-DECISIONS 100)
  assert.equal(ALLEY_MIN_ZOOM, 16);
  assert.ok(SOLID_MIN_ZOOM < BESIDE_ROAD_MIN_ZOOM && BESIDE_ROAD_MIN_ZOOM < ALLEY_MIN_ZOOM, "the stops rise");
  for (const tier of [1, 2, 3]) {
    const alley = { tier, alley: true };
    for (const zoom of [14, 15]) assert.deepEqual(drawnAtZoom(alley, zoom), {}, `LTS ${tier} alley at z${zoom}`);
    for (const zoom of [16, 18]) assert.equal(drawnAtZoom(alley, zoom)[`stress-${tier}`].opacity, FAINT.opacity);
    // Below z16 no layer takes an alley at all, so the tile worker does not lay it out for nothing (fe-perf-5).
    for (const zoom of [14, 15]) assert.deepEqual(stressOverlayLayers("stress").filter((layer) => draws(layer, alley, zoom)).map((layer) => layer.id), [], `z${zoom}`);
    assert.ok(stressOverlayLayers("stress").some((layer) => draws(layer, alley, ALLEY_MIN_ZOOM)));
    // A street is drawn as before at every zoom.
    for (const zoom of [14, 15, 16]) assert.ok(draws(stressLayers().find((l) => l.id === `stress-${tier}`), { tier }, zoom));
  }
  // Not an alley in the source: a tier-5 road the transform marks service=alley
  // in Valhalla's extract reaches the tiles as a road.
  const avoid = drawnAtZoom({ tier: 5 }, 14)["stress-5"];
  assert.deepEqual(avoid, { opacity: 1, width: DEFAULT_TIERS[4].width });
  const avoidLayer = stressLayers().find((l) => l.id === "stress-5");
  // Its colour when paved: the expression is the surface's (OWNER-DECISIONS 302).
  // Gravel (unpaved, not rough) grey since 2026-10-21.
  assert.equal(paintValue(avoidLayer, "line-color", { tier: 5 }), DEFAULT_TIERS[4].color);
  assert.equal(paintValue(avoidLayer, "line-color", { tier: 5, unpaved: true, rough: true }), DEFAULT_TIERS[4].unpavedColor);
  assert.equal(paintValue(avoidLayer, "line-color", { tier: 5, unpaved: true }), DEFAULT_TIERS[4].gravelColor);
});

// ---- surface unknown (OWNER-DECISIONS 376, A: PARK-TRAILS-investigation.md) ------------------

test("a trail with no surface mapped draws as its own dashed line: no rails, no solid edge, not brown (376, A)", () => {
  const unknown = { tier: 1, facility: "path", trail: true };
  for (const when of ["weekend", "weekday_rush", "weekday_offpeak"]) {
    assert.deepEqual(drawnBy(when, unknown), ["stress-unknown", "stress-unknown-casing"], `${when}: neither the path rails nor the tier's solid line and edge`);
    // The surface known is as it was: a paved path has its rails and edge, an unpaved one is brown with its mark.
    assert.deepEqual(drawnBy(when, { ...unknown, unpaved: false }), ASPATH);
    assert.deepEqual(drawnBy(when, { ...unknown, unpaved: true }), ["stress-1", "stress-casing-1", "stress-unpaved-1"]);
    // A road with no surface tag (nearly every street) is not one: it draws as it did.
    assert.deepEqual(drawnBy(when, { tier: 1, facility: "none", trail: false }), ["stress-1", "stress-casing-1"]);
    // A road closed to cars for good, with no surface tag, keeps its rails (it is not a trail).
    assert.deepEqual(drawnBy(when, { tier: 1, facility: "path", trail: false }), ASPATH);
    // A protected trail the tiles do not call roadside keeps its protected-lane rails over its dashes.
    assert.deepEqual(drawnBy(when, { tier: 1, facility: "protected", trail: true }), ["facility-protected", "stress-unknown", "stress-unknown-casing"]);
    // 403: a trail beside a road with no surface mapped draws as the paved path it most likely is.
    assert.deepEqual(drawnBy(when, { ...unknown, roadside: true }), ASPATH, `${when}: a roadside path keeps its rails`);
    assert.deepEqual(
      drawnBy(when, { tier: 1, facility: "protected", trail: true, roadside: true }),
      drawnBy(when, { tier: 1, facility: "protected", trail: true, unpaved: false }),
      `${when}: a sidepath keeps its protected-lane look`,
    );
    // Its surface, where mapped, still decides: an unpaved roadside trail is brown with its mark.
    assert.deepEqual(drawnBy(when, { ...unknown, roadside: true, unpaved: true }), ["stress-1", "stress-casing-1", "stress-unpaved-1"]);
    // A tier other than 1 (an override on a trail) is drawn as it is: nothing is left undrawn.
    assert.deepEqual(drawnBy(when, { tier: 2, facility: "path", trail: true }), ["stress-2", "stress-casing-2", "stress-gap-2"]);
  }
  // At z10-11 a merged feature carries the same properties, and the ride time still decides whether a timed road is drawn.
  const timed = { tier: 1, facility: "path", trail: true, car_free_only: "weekend" };
  assert.deepEqual(drawnBy("weekend", timed), ["stress-unknown", "stress-unknown-casing"]);
  assert.deepEqual(drawnBy("weekday_offpeak", timed), []);
});

test("the surface-unknown line is told apart by shape: short even dashes no tier, rail or mark has, and its edge dashed to match, plain and strong", () => {
  assert.equal(UNKNOWN_SURFACE_DASH.length % 2, 0);
  const [on, off] = UNKNOWN_SURFACE_DASH;
  assert.ok(on >= off && on <= 2 * off, "dashes with real gaps: neither near-solid nor dots");
  const others = [...tiersFor("blended").map((t) => t.dash), ...FACILITIES.map((f) => f.dash), UNPAVED_DASH];
  assert.ok(!others.some((d) => JSON.stringify(d) === JSON.stringify(UNKNOWN_SURFACE_DASH)));
  for (const palette of Object.keys(PALETTES)) {
    for (const strong of [false, true]) {
      const tiers = tiersFor(palette, strong);
      const [edge, line] = unknownSurfaceLayers("s", undefined, tiers);
      assert.deepEqual([edge.id, line.id], ["stress-unknown-casing", "stress-unknown"]);
      assert.deepEqual(line.paint["line-dasharray"], UNKNOWN_SURFACE_DASH);
      const f = { tier: 1, facility: "path", trail: true };
      // The line is LTS 1's own colour and width; its edge LTS 1's casing: only the shape says "unknown".
      assert.equal(paintValue(line, "line-color", f, 14), tiers[0].color);
      assert.equal(paintValue(edge, "line-color", f, 14), tiers[0].casing);
      for (const zoom of [10, 11, 12, 14]) {
        const lineWidth = paintValue(line, "line-width", f, zoom);
        const edgeWidth = paintValue(edge, "line-width", f, zoom);
        assert.ok(edgeWidth > lineWidth, `z${zoom}: the edge shows beyond the line`);
        // The edge's dashes are the line's in pixels, so each dash has its edge and each gap shows the base map.
        const edgeDash = paintValue(edge, "line-dasharray", f, zoom);
        UNKNOWN_SURFACE_DASH.forEach((d, i) => assert.ok(Math.abs(edgeDash[i] * edgeWidth - d * lineWidth) < 1e-9, `z${zoom} ${palette} ${strong}: ${edgeDash} x ${edgeWidth} against ${d} x ${lineWidth}`));
      }
    }
  }
});

test("no layer of a surface-unknown trail draws the path rails or the dark continuous edge", () => {
  const layers = stressOverlayLayers("s");
  const unknown = { tier: 1, facility: "path", trail: true };
  const drawn = layers.filter((l) => draws(l, unknown)).map((l) => l.id);
  assert.ok(!drawn.includes("facility-path") && !drawn.includes("stress-casing-1") && !drawn.includes("stress-1"), drawn.join());
  assert.ok(drawn.includes("stress-unknown") && drawn.includes("stress-unknown-casing"));
});



// THE POPULAR CORRIDORS AND THE DRAWING PRIORITY (the owner, 2026-10-21: "make those streets show more
// pronounced than other roads"; "When the roads get crowded with zoom, go in this rough priority: Off road path,
// protected bike lane, painted bike lane, then the long calm streets").

test("in a city grid a busy road's rails wait for zoom 14 unless it is a popular corridor; a rural road's and a calm way's show at every zoom (declutter, 2026-10-21)", () => {
  const busy = facilityLayers("s", undefined, undefined, true);
  for (const layer of busy) {
    const opacity = (zoom, props) => paintValue(layer, "line-opacity", { tier: 4, facility: layer.id.split("-")[1], ...props }, zoom);
    assert.equal(opacity(13, { dense: true }), 0, `${layer.id} z13 downtown`);
    assert.equal(opacity(13, { dense: true, popular: 2 }), 1, `${layer.id} z13 on a popular corridor`);
    assert.equal(opacity(13, {}), 1, `${layer.id} z13 rural ("Here it looks fine")`);
    assert.equal(opacity(BUSY_RAILS_MIN_ZOOM, { dense: true }), 1, `${layer.id} z14`);
  }
});

// The owner, 2026-10-23: "Kind of like how you'd see interstate highways at highest zoom, then arterial roads, then
// collector roads, then the neighborhood streets for cars. For bikes, we want something similar."
test("the city ladder: in a city grid the paths, protected lanes, popular corridors and calm streets from z12, painted lanes from z13, the rest from z14; a rural way at every zoom", () => {
  assert.deepEqual(CITY_LADDER, { major: 12, lane: 13, street: 14 });
  const cases = [
    // [props, first zoom in a city grid]
    [{ facility: "path", trail: true }, 12],
    [{ facility: "protected" }, 12],
    [{ facility: "none", popular: 2 }, 12],
    [{ facility: "none", calm: true }, 12],
    [{ facility: "none", trail: true, trail_name: "Metropolitan Branch Trail" }, 12],
    [{ facility: "none", car_free: "weekend" }, 12],
    [{ facility: "lane" }, 13],
    [{ facility: "none", popular: 1 }, 13],
    [{ facility: "none" }, 14],
    [{ facility: "none", trail: true }, 14], // a sidewalk
    [{}, 14],
  ];
  for (const layer of [...stressLayers("s"), ...stressCasingLayers("s")]) {
    const tier = Number(layer.id.at(-1));
    if (tier >= BUSY_MIN_TIER) continue;
    for (const [props, first] of cases) {
      for (const zoom of [12, 13, 14]) {
        const opacity = paintValue(layer, "line-opacity", { tier, dense: true, ...props }, zoom);
        assert.equal(opacity > 0, zoom >= first, `${layer.id} ${JSON.stringify(props)} z${zoom}`);
        assert.ok(paintValue(layer, "line-opacity", { tier, ...props }, zoom) > 0, `${layer.id} rural ${JSON.stringify(props)} z${zoom}`);
      }
    }
  }
  // A busy road waits for z14 in a city grid unless it is a popular corridor, bike lane or not.
  for (const layer of stressLayers("s").filter((l) => Number(l.id.at(-1)) >= BUSY_MIN_TIER)) {
    const tier = Number(layer.id.at(-1));
    const at = (props, zoom) => paintValue(layer, "line-opacity", { tier, dense: true, ...props }, zoom);
    for (const zoom of [12, 13]) {
      assert.equal(at({ facility: "lane" }, zoom), 0, `${layer.id} z${zoom}`);
      assert.ok(at({ facility: "none", popular: POPULAR_PRIORITY_MIN_CLASS }, zoom) > 0, `${layer.id} popular z${zoom}`);
    }
    assert.ok(at({ facility: "none" }, 14) > 0, `${layer.id} z14`);
  }
});

test("an on- or off-ramp waits for z14 in a city grid or not, unless it carries a bike route", () => {
  // The owner, 2026-10-23: "the various onramps and offramps aren't needed at this level".
  for (const layer of [...stressLayers("s"), ...stressCasingLayers("s")]) {
    const tier = Number(layer.id.at(-1));
    const at = (props, zoom) => paintValue(layer, "line-opacity", { tier, facility: "none", link: true, ...props }, zoom);
    for (const dense of [true, false]) {
      for (const zoom of [12, 13]) assert.equal(at({ dense }, zoom), 0, `${layer.id} dense ${dense} z${zoom}`);
      assert.ok(at({ dense }, 14) > 0, `${layer.id} dense ${dense} z14`);
      assert.ok(at({ dense, popular: POPULAR_PRIORITY_MIN_CLASS }, 12) > 0, `${layer.id} popular ramp z12`);
    }
  }
});

test("the network's shape at z12-13: a join from z12 busy or not, an orphan and a dead end at z14", () => {
  // The owner, 2026-10-23: "If it doesn't connect to anything, don't include it", "all these cul-de-sacs. They aren't
  // useful for transportation", "connect the lanes across roads".
  for (const layer of [...stressLayers("s"), ...stressCasingLayers("s")]) {
    const tier = Number(layer.id.at(-1));
    const at = (props, zoom) => paintValue(layer, "line-opacity", { tier, facility: "none", ...props }, zoom);
    for (const dense of [true, false]) {
      for (const zoom of [12, 13]) {
        for (const overview of [1, 4]) assert.ok(at({ dense, overview }, zoom) > 0, `${layer.id} join ${overview} z${zoom}`);
        assert.equal(at({ dense, overview: 2, facility: "path" }, zoom), 0, `${layer.id} orphan z${zoom}`);
        assert.equal(at({ dense, overview: 3 }, zoom), 0, `${layer.id} dead end z${zoom}`);
        assert.equal(at({ dense, overview: 3, calm: true }, zoom), 0, `${layer.id} calm cul-de-sac z${zoom}`);
        assert.equal(at({ dense, overview: 1, link: true }, zoom), 0, `${layer.id} ramp join z${zoom}`);
      }
      for (const overview of [2, 3]) assert.ok(at({ dense, overview }, 14) > 0, `${layer.id} ${overview} z14`);
    }
    if (tier < BUSY_MIN_TIER) assert.ok(at({ dense: true, overview: 3, facility: "path" }, 12) > 0, `${layer.id} path dead end`);
  }
});

test("the calm tiers' rails come in with their line in a city grid; at every zoom elsewhere", () => {
  for (const layer of facilityLayers("s")) {
    const facility = layer.id.split("-")[1];
    const at = (zoom, props = {}) => paintValue(layer, "line-opacity", { tier: 2, facility, ...props }, zoom);
    const first = facility === "lane" ? 13 : 12;
    for (const zoom of [12, 13, 14]) {
      assert.equal(at(zoom, { dense: true }) > 0, zoom >= first, `${layer.id} z${zoom} downtown`);
      assert.equal(at(zoom), 1, `${layer.id} z${zoom} rural`);
    }
  }
});

test("the drawing priority: a path over a protected lane over a painted lane over a long calm street over the rest", () => {
  const expression = spec.createExpression(drawPriority("weekday_offpeak"), "line-sort-key", spec.latest.layout_line["line-sort-key"]);
  assert.equal(expression.result, "success", JSON.stringify(expression.value));
  const key = (props) => expression.value.evaluate({ zoom: 14 }, { type: 2, properties: props, geometry: [] });
  const path = key({ tier: 1, facility: "path" });
  const protectedLane = key({ tier: 1, facility: "protected" });
  const lane = key({ tier: 2, facility: "lane" });
  const calm = key({ tier: 2, facility: "none", calm: true });
  const plain = key({ tier: 2, facility: "none" });
  assert.ok(path > protectedLane && protectedLane > lane && lane > calm && calm > plain, [path, protectedLane, lane, calm, plain].join(" "));
  // The popular class breaks ties inside a step, never across one.
  assert.ok(key({ tier: 2, facility: "lane", popular: 3 }) < protectedLane);
  assert.ok(key({ tier: 2, facility: "none", calm: true, popular: 3 }) < lane);
  assert.ok(CALM_STREET_PRIORITY + 3 < FACILITY_PRIORITY.lane);
  for (const layer of [...stressLayers("s"), ...stressCasingLayers("s")]) {
    assert.deepEqual(layer.layout["line-sort-key"], drawPriority("weekday_offpeak"), layer.id);
  }
});

test("the overlay draws each tier group calmest on top, so a busy road does not paint over a path", () => {
  const ids = stressOverlayLayers("s").map((l) => l.id);
  for (const kind of ["stress-casing", "stress"]) {
    const order = [5, 4, 3, 2, 1].map((tier) => ids.indexOf(`${kind}-${tier}`));
    assert.deepEqual([...order].sort((a, b) => a - b), order, `${kind}: Avoid lowest, LTS 1 on top`);
  }
});

test("a 1.5 trail whose surface is not mapped keeps its surface-unknown dashes: no half-step layer draws over it (376; the review of #780)", () => {
  const halves = (properties) => [...halfRingLayers("stress"), ...halfStepLayers("stress")].filter((layer) => draws(layer, properties, 16)).map((layer) => layer.id);
  assert.deepEqual(halves({ tier: 1, half: true, facility: "path", trail: true }), [], "surface not mapped");
  assert.deepEqual(halves({ tier: 1, half: true, facility: "path", trail: true, unpaved: false }).sort(), ["stress-half-1", "stress-half-outline-1", "stress-half-ring-1"]);
});

test("a half step's ring is never drawn on an unpaved way, in every palette, the switch off and on (test-strength S7)", () => {
  let unpavedDrawn = 0;
  let ringed = 0;
  for (const palette of Object.keys(PALETTES)) {
    for (const strong of [false, true]) {
      const tiers = tiersFor(palette, strong);
      for (const layer of halfRingLayers("stress", undefined, tiers)) {
        const tier = Number(layer.id.slice("stress-half-ring-".length));
        const ring = halfStep(tier, tiers).ring;
        const paved = { tier, half: true, unpaved: false };
        const unpaved = { tier, half: true, unpaved: true };
        if (ring && draws(layer, paved, 16)) {
          ringed += 1;
          assert.equal(paintValue(layer, "line-color", paved, 16), ring, `${palette} ${tier}.5 paved: its ring`);
        }
        if (!draws(layer, unpaved, 16)) continue;
        unpavedDrawn += 1;
        const colour = paintValue(layer, "line-color", unpaved, 16);
        assert.ok(colour === "rgba(0, 0, 0, 0)" || (typeof colour === "object" && colour.a === 0), `${palette}${strong ? " strong" : ""} ${tier}.5 unpaved: no ring (${JSON.stringify(colour)})`);
      }
    }
  }
  assert.ok(ringed >= 4, "the default's 3.5 and 4.5 rings are drawn on paved ways, the switch off and on");
  assert.ok(unpavedDrawn > 0, "the ring layers reach unpaved half steps, so their colour is what keeps the ring off");
});

test("past zoom 7 the national bike routes draw in the overlay, and stop where the trails start", () => {
  const [spines] = spineLayers("s");
  assert.equal(spines["source-layer"], "spines");
  assert.equal(spines.maxzoom, 7);
  assert.ok(stressOverlayLayers("s").some((l) => l.id === spines.id));
  const everyRowFaded = { levels: [], surfaces: ["paved"], facilities: ["none", "path"], mtb: [] };
  assert.equal(fadeOverlayLayer(spines, everyRowFaded), spines, "no row of the key fades them");
  assert.ok(spines.paint["line-width"].at(-1) < spineLayers("s", [{ strong: true }])[0].paint["line-width"].at(-1), "wider with the accessibility switch");
});
