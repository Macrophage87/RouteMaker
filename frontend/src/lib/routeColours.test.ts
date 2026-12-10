import { test } from "node:test";
import assert from "node:assert/strict";
import { FACILITIES, HALF_STEP_DASH, HALF_STEP_TOP_DASH, contrastRatio, currentTiers, scaledDash, setAccessibility } from "../stressStyle.js";
import type { StressSpan } from "./api.ts";
import { haversineM, type LonLat } from "./geo.ts";
import {
  ROUTE_AVOID_HALO,
  ROUTE_AVOID_MAGENTA,
  ROUTE_AVOID_MARK,
  ROUTE_AVOID_MARK_DASH,
  ROUTE_BLUE,
  ROUTE_CASING_PLAIN,
  ROUTE_SECTION_WIDTHS,
  ROUTE_SIDEWALK,
  ROUTE_SIDEWALK_DASH,
  routeClasses,
  routeLegend,
  routeMarkDash,
  routeMarkWidth,
  routePaint,
  routeSections,
  sectionFeatures,
  spanClass,
} from "./routeColours.ts";
import { UNRATED } from "./stressBar.ts";
import { ROUTE_AVOID_LAYER_ID, dashedRouteKeys, routeAvoidLayer, routeDashLayers, routeHalfLayers } from "./mapGlue.ts";
import { readFileSync } from "node:fs";

// A straight line east along 38.9 N, one vertex every 0.001 degrees (~86.6 m).
const LINE: LonLat[] = Array.from({ length: 11 }, (_, i) => [-77.05 + i * 0.001, 38.9] as LonLat);
const LENGTH = LINE.slice(1).reduce((sum, p, i) => sum + haversineM(LINE[i], p), 0);

function span(from_m: number, to_m: number, tier: number | null, facility: StressSpan["facility"] = "none"): StressSpan {
  return { from_m, to_m, tier, facility };
}

test("each class is drawn in the stress map's own colour, from the shared tokens", () => {
  // OWNER-DECISIONS item 81; the tiles lane owns the palette (item 74).
  for (const tier of currentTiers()) {
    if (tier.tier === 5) continue;
    assert.equal(spanClass({ tier: tier.tier, facility: "none" }).color, tier.color, `LTS ${tier.tier}`);
  }
  // Avoid on the route is one magenta (OWNER-DECISIONS 397), paved or unpaved.
  assert.equal(spanClass({ tier: 5, facility: "none" }).color, ROUTE_AVOID_MAGENTA);
  assert.equal(spanClass({ tier: 5, facility: "none", unpaved: true }).color, ROUTE_AVOID_MAGENTA);
  const path = FACILITIES.find((f) => f.facility === "path");
  assert.equal(spanClass({ tier: 2, facility: "path" }).color, path?.color);
  assert.equal(spanClass({ tier: null, facility: null }).color, UNRATED.color);
  assert.equal(spanClass({ tier: 9, facility: "lane" }).key, "unknown", "a tier the style does not know");
});

test("Avoid is magenta on the route in every palette, over a near-black halo 3:1 from it, and only where the route rides it (397)", () => {
  for (const on of [false, true]) {
    setAccessibility(on, { remember: false });
    try {
      for (const key of ["5", "u5"]) {
        const c = routeClasses().find((x) => x.key === key)!;
        assert.equal(c.color, ROUTE_AVOID_MAGENTA, `${key}${on ? " (high contrast)" : ""}`);
        assert.equal(c.halo, ROUTE_AVOID_HALO);
        assert.ok(contrastRatio(c.color, c.halo) >= 3, `${contrastRatio(c.color, c.halo).toFixed(2)}:1`);
      }
    } finally {
      setAccessibility(false, { remember: false });
    }
  }
  // The map's own Avoid roads keep the palette's colour: the default's is the same magenta since the owner's
  // pick of 2026-10-31, the colour-blind-friendly palette's its own blue-black.
  assert.equal(currentTiers().find((t) => t.tier === 5)?.color, ROUTE_AVOID_MAGENTA);
  setAccessibility(true, { remember: false });
  try {
    assert.notEqual(currentTiers().find((t) => t.tier === 5)?.color, ROUTE_AVOID_MAGENTA);
  } finally {
    setAccessibility(false, { remember: false });
  }
  assert.equal(routeLegend([span(0, 100, 2), span(100, 200, 3)]).some((r) => r.key === "5"), false, "no Avoid entry on a route without Avoid");
  assert.equal(routeLegend([span(0, 100, 2), span(100, 200, 5)]).find((r) => r.key === "5")?.color, ROUTE_AVOID_MAGENTA);
});

test("traffic-free comes before the tier, and a lane is its tier", () => {
  assert.equal(spanClass({ tier: 1, facility: "path" }).key, "path");
  assert.equal(spanClass({ tier: 3, facility: "lane" }).key, "3");
  assert.equal(spanClass({ tier: 5, facility: "protected" }).key, "5");
  assert.equal(spanClass({ tier: null, facility: "path" }).key, "path");
  // But Avoid comes before traffic-free, so the route line matches the chart's magenta (r3 N3).
  assert.equal(spanClass({ tier: 5, facility: "path" }).key, "5");
  assert.equal(spanClass({ tier: 5, facility: "path" }).color, ROUTE_AVOID_MAGENTA);
});

test("a paved Avoid section carries the white dash-dot, in every palette; nothing else does, and an unpaved Avoid keeps its dots instead", () => {
  for (const on of [false, true]) {
    setAccessibility(on, { remember: false });
    try {
      // A Mass Ride's Avoid ("mavoid") is the route's Avoid too (397), with the same mark.
      for (const c of routeClasses()) assert.equal(c.mark, c.key === "5" || c.key === "mavoid" ? ROUTE_AVOID_MARK : undefined, `${c.key}${on ? " (high contrast)" : ""}`);
      const features = sectionFeatures(routeSections(LINE, [span(0, 300, 3), span(300, 600, 5), span(600, 900, 5, "none")].map((s, i) => (i === 2 ? { ...s, unpaved: true } : s)))).features;
      assert.deepEqual(features.map((f) => [f.properties.key, f.properties.avoid, f.properties.unpaved]), [["3", false, false], ["5", true, false], ["u5", false, true]]);
    } finally {
      setAccessibility(false, { remember: false });
    }
  }
  assert.ok(contrastRatio(ROUTE_AVOID_MARK, ROUTE_AVOID_MAGENTA) >= 3);
  // Its dash is a dash-dot, unlike the unpaved mark's even dots.
  assert.equal(ROUTE_AVOID_MARK_DASH.length, 4);
  assert.notEqual(ROUTE_AVOID_MARK_DASH[0], ROUTE_AVOID_MARK_DASH[2]);
  // The map layer that draws it: only the marked sections, in their mark colour, above the unpaved dots.
  const layer = routeAvoidLayer("route-stress");
  assert.equal(layer.id, ROUTE_AVOID_LAYER_ID);
  assert.deepEqual(layer.filter, ["==", ["get", "avoid"], true]);
  assert.deepEqual(layer.paint["line-color"], ["get", "mark"]);
  assert.deepEqual(layer.paint["line-dasharray"], [...ROUTE_AVOID_MARK_DASH]);
  // At each feature's own mark width, which is the class's (r4 mutation NIT 7).
  assert.deepEqual(layer.paint["line-width"], ["get", "markWidth"]);
  const avoidFeature = sectionFeatures(routeSections(LINE, [span(0, 300, 5)])).features[0];
  const avoidClass = routeClasses().find((c) => c.key === "5")!;
  assert.equal(avoidFeature.properties.markWidth, routeMarkWidth(avoidClass.width));
  const mapView = readFileSync(new URL("../MapView.tsx", import.meta.url), "utf8");
  const unpavedAt = mapView.indexOf("map.addLayer(routeUnpavedLayer(");
  const avoidAt = mapView.indexOf("map.addLayer(routeAvoidLayer(");
  assert.ok(unpavedAt > 0 && avoidAt > unpavedAt && avoidAt < mapView.indexOf("id: ROUTE_LINE_LAYER,"));
  // The legend's swatch draws it too: the same dash-dot, in SVG units of the mark's width (r4 mutation NIT 8).
  const w = avoidClass.width;
  assert.equal(routeMarkDash(w), ROUTE_AVOID_MARK_DASH.map((d) => d * routeMarkWidth(w)).join(" "));
  const dash = routeMarkDash(w).split(" ").map(Number);
  assert.equal(dash.length, 4);
  assert.ok(dash[0] > dash[2] && dash[1] === dash[3], `a dash, a gap, a dot, a gap: ${routeMarkDash(w)}`);
  const legend = readFileSync(new URL("../FacilityBreakdown.tsx", import.meta.url), "utf8");
  const markAt = legend.indexOf("{row.mark && (");
  assert.ok(markAt > 0, "the swatch draws the mark wherever the row has one");
  const swatch = legend.slice(markAt, legend.indexOf("</svg>", markAt));
  assert.match(swatch, /stroke=\{row\.mark\}/);
  assert.match(swatch, /strokeWidth=\{routeMarkWidth\(row\.width\)\}/);
  assert.match(swatch, /strokeDasharray=\{routeMarkDash\(row\.width\)\}/);
});

test("the legend's classes are traffic-free, the concrete sidewalk, the five tiers with the half steps between them, the five unpaved browns, the five gravel greys, the Mass Ride's four bands and Avoid, then not rated", () => {
  assert.deepEqual(
    routeClasses().map((c) => c.key),
    ["path", "sidewalk", "1", "1h", "2", "2h", "3", "3h", "4", "4h", "5", "u1", "u2", "u3", "u4", "u5", "g1", "g2", "g3", "g4", "g5", "m0", "m1", "m2", "m3", "mavoid", "unknown"],
  );
  for (const c of routeClasses()) assert.ok(c.short && c.label && /^#[0-9a-f]{6}$/i.test(c.color), c.key);
});

test("the line is cut where the sections meet, in route order, with no gap", () => {
  // Three sections on a 1000 m trace: the line is drawn about 866 m long, so
  // the cuts are scaled to it.
  const sections = routeSections(LINE, [span(0, 300, 3), span(300, 700, 1, "path"), span(700, 1000, 4)]);
  assert.ok(sections);
  assert.deepEqual(
    sections.map((s) => s.key),
    ["3", "path", "4"],
  );
  assert.deepEqual(sections[0].coordinates[0], LINE[0]);
  assert.deepEqual(sections[2].coordinates.at(-1), LINE.at(-1));
  for (let i = 1; i < sections.length; i += 1) {
    assert.deepEqual(sections[i].coordinates[0], sections[i - 1].coordinates.at(-1), "sections meet");
  }
  const lengths = sections.map((s) => s.coordinates.slice(1).reduce((sum, p, i) => sum + haversineM(s.coordinates[i], p), 0));
  assert.ok(Math.abs(lengths[0] - 0.3 * LENGTH) < 1, `first ${lengths[0]}`);
  assert.ok(Math.abs(lengths[1] - 0.4 * LENGTH) < 1, `second ${lengths[1]}`);
  assert.ok(Math.abs(lengths.reduce((a, b) => a + b, 0) - LENGTH) < 0.01);
});

test("a cut between two vertices lands on the line between them", () => {
  const sections = routeSections(LINE, [span(0, 50, 2), span(50, 100, 4)]);
  assert.ok(sections);
  const cut = sections[0].coordinates.at(-1) as LonLat;
  assert.ok(Math.abs(cut[0] - (-77.05 + 0.005)) < 1e-9, `${cut[0]}`);
  assert.equal(cut[1], 38.9);
});

test("adjacent sections of one class are drawn as one", () => {
  const sections = routeSections(LINE, [span(0, 100, 2, "none"), span(100, 200, 2, "lane"), span(200, 300, 3)]);
  assert.deepEqual(
    sections?.map((s) => s.key),
    ["2", "3"],
  );
});

test("no usable sections draws the route in one colour, as before", () => {
  assert.equal(routeSections(LINE, undefined), null);
  assert.equal(routeSections(LINE, []), null);
  assert.equal(routeSections(LINE, [span(10, 100, 1)]), null, "not from 0");
  assert.equal(routeSections(LINE, [span(0, 100, 1), span(120, 200, 2)]), null, "a gap");
  assert.equal(routeSections(LINE, [span(0, 0, 1)]), null, "empty");
  assert.equal(routeSections([LINE[0]], [span(0, 100, 1)]), null, "one point");
  assert.equal(routeSections([LINE[0], LINE[0]], [span(0, 100, 1)]), null, "no length");
});

test("one section covers the whole line", () => {
  const sections = routeSections(LINE, [span(0, 1234, null, null)]);
  assert.equal(sections?.length, 1);
  assert.equal(sections?.[0].key, "unknown");
  assert.deepEqual(sections?.[0].coordinates, LINE);
});

test("the sections become one GeoJSON feature each, coloured", () => {
  const collection = sectionFeatures(routeSections(LINE, [span(0, 500, 1), span(500, 1000, 5)]));
  assert.equal(collection.features.length, 2);
  assert.equal(collection.features[1].properties.color, ROUTE_AVOID_MAGENTA, "Avoid on the route is magenta (397)");
  assert.equal(collection.features[0].properties.color, currentTiers()[0].color);
  assert.equal(collection.features[1].properties.key, "5");
  assert.deepEqual(sectionFeatures(null), { type: "FeatureCollection", features: [] });
});

test("the legend lists this route's classes with their length, miles first", () => {
  const rows = routeLegend([span(0, 1609, 4), span(1609, 2000, 1, "path"), span(2000, 3609, 4)]);
  assert.deepEqual(
    rows.map((r) => [r.key, r.metres]),
    [
      ["path", 391],
      ["4", 3218],
    ],
  );
  assert.deepEqual(routeLegend(undefined), []);
});

test("with sections the casing is the route's blue and the one-colour line is hidden", () => {
  assert.deepEqual(routePaint(true, false), { lineOpacity: 0, sectionOpacity: 1, haloOpacity: 1, casingColor: ROUTE_BLUE });
  assert.deepEqual(routePaint(false, false), { lineOpacity: 1, sectionOpacity: 0, haloOpacity: 0, casingColor: ROUTE_CASING_PLAIN });
  assert.deepEqual(routePaint(true, true), { lineOpacity: 0, sectionOpacity: 0.45, haloOpacity: 0.45, casingColor: ROUTE_BLUE });
  assert.equal(routePaint(false, true).lineOpacity, 0.45);
});

test("a half step is a section of its own, in its own colour between its two levels (2026-10-30, 2026-10-31)", () => {
  const half = (tier: number, extra: Partial<StressSpan> = {}): StressSpan => ({ ...span(0, 100, tier), half: true, ...extra });
  // The default palette: 3.5 is today's orange, 4.5 a dark red.
  assert.equal(spanClass(half(3)).key, "3h");
  assert.equal(spanClass(half(3)).color, "#f28c28");
  assert.equal(spanClass(half(4)).color, "#560a0e");
  assert.equal(spanClass(half(3)).short, "LTS 3.5");
  assert.equal(spanClass(half(1)).label, "Probably comfortable for older children");
  for (const tier of [1, 2, 3, 4]) {
    const c = spanClass(half(tier));
    assert.notEqual(c.color, spanClass(span(0, 100, tier)).color, `${tier}.5 differs from ${tier}`);
    assert.notEqual(c.color, spanClass(span(0, 100, tier + 1)).color, `${tier}.5 differs from ${tier + 1}`);
    assert.equal(c.halfDash, undefined, "no dash where it has a colour of its own");
    assert.ok(c.width > spanClass(span(0, 100, tier)).width && c.width < spanClass(span(0, 100, tier + 1)).width);
  }
  // A path, Avoid and an unpaved half step keep their own classes.
  assert.equal(spanClass(half(2, { facility: "path" })).key, "path");
  assert.equal(spanClass(half(2, { unpaved: true, rough: true })).key, "u2");
  // Sections split where the half changes, and the legend lists the half step between its levels.
  const spans = [span(0, 100, 3), { ...span(100, 200, 3), half: true }, span(200, 300, 4)];
  assert.deepEqual(routeSections(LINE, spans)?.map((s) => s.key), ["3", "3h", "4"]);
  assert.deepEqual(routeLegend(spans).map((r) => r.key), ["3", "3h", "4"]);
  // An older API (no `half`) draws as before.
  assert.equal(spanClass(span(0, 100, 3)).key, "3");
});

test("in the colour-blind-friendly palette a half step keeps its level's colour with the next level's dash over it, on the route as on the map", () => {
  setAccessibility(true, { remember: false });
  try {
    const half = { ...span(0, 100, 2), half: true };
    const c = spanClass(half);
    assert.equal(c.key, "2h");
    assert.equal(c.color, spanClass(span(0, 100, 2)).color);
    assert.equal(c.halfDash, spanClass(span(0, 100, 3)).color);
    const features = sectionFeatures(routeSections(LINE, [span(0, 500, 1), { ...span(500, 1000, 4), half: true }])).features;
    assert.deepEqual(features.map((f) => [f.properties.key, f.properties.half]), [["1", false], ["4h", true]]);
    assert.equal(features[1].properties.halfDash, currentTiers().find((t) => t.tier === 5)?.color, "4.5's dash is Avoid's colour (441s)");
  } finally {
    setAccessibility(false, { remember: false });
  }
  // The route's half-step layers: 1.5 to 3.5 in the sparse dash, 4.5 in Avoid's dash-dot (441s) over its
  // white outline (458b, as the map's; the review of #780), a pixel wider each side with the dash scaled to it.
  const layers = routeHalfLayers();
  const top = ROUTE_SECTION_WIDTHS["4h"];
  assert.deepEqual(layers.map((l) => [l.id, l.paint["line-dasharray"]]), [
    ["route-half", HALF_STEP_DASH],
    ["route-half-top-outline", scaledDash(HALF_STEP_TOP_DASH, top, top + 2)],
    ["route-half-top", HALF_STEP_TOP_DASH],
  ]);
  assert.match(JSON.stringify(layers[2].filter), /"4h"/);
  assert.deepEqual(layers[1].paint["line-color"], ["get", "halfOutline"]);
  setAccessibility(true, { remember: false });
  try {
    const outlined = sectionFeatures(routeSections(LINE, [{ ...span(0, 1000, 4), half: true }])).features[0].properties;
    assert.equal(outlined.halfOutline, "#ffffff");
    assert.ok(contrastRatio(outlined.halfOutline, outlined.halfDash) >= 3 && contrastRatio(outlined.halfOutline, outlined.color) >= 3);
    const plainDash = sectionFeatures(routeSections(LINE, [{ ...span(0, 1000, 2), half: true }])).features[0].properties;
    assert.equal(plainDash.halfOutline, "rgba(0, 0, 0, 0)", "no outline where the dash is 3:1 from its line");
  } finally {
    setAccessibility(false, { remember: false });
  }
  // Off, no feature carries a dash.
  const plain = sectionFeatures(routeSections(LINE, [{ ...span(0, 1000, 4), half: true }])).features;
  assert.equal(plain[0].properties.half, false);
});

// The owner, 2026-12-10: "Sidewalks on paths still show up as red. Let's make it clear that this is a sidewalk, not a
// stressful road", then "Maybe make it grey with dashes, so it looks like concrete?".
test("a sidewalk section is drawn as dashed concrete, not in the level the router prices it at", () => {
  const sections = routeSections(LINE, [span(0, 300, 3), { ...span(300, 700, 4), sidewalk: true }, span(700, 1000, 4)]);
  assert.ok(sections);
  assert.deepEqual(
    sections.map((s) => s.key),
    ["3", "sidewalk", "4"],
  );
  const concrete = sections[1];
  assert.equal(concrete.color, ROUTE_SIDEWALK.color);
  assert.equal(concrete.halo, ROUTE_SIDEWALK.halo);
  assert.deepEqual(concrete.dash, ROUTE_SIDEWALK_DASH);
  assert.notEqual(concrete.color, sections[2].color, "not the red of the LTS 4 road after it");
  // Its joints are its halo showing through the dash: 3:1 or more from the concrete.
  assert.ok(contrastRatio(ROUTE_SIDEWALK.color, ROUTE_SIDEWALK.halo) >= 3);
  // The map draws it in a dashed layer of its own, and the solid layer leaves it out.
  assert.ok(routeDashLayers().some((layer) => layer.id === "route-dash-sidewalk"));
  assert.ok(dashedRouteKeys().includes("sidewalk"));
  // An older API, with no `sidewalk`, keeps the level's colour.
  assert.equal(spanClass(span(0, 100, 4)).key, "4");
  // The legend names it.
  const legend = routeLegend([span(0, 300, 3), { ...span(300, 700, 4), sidewalk: true }]);
  assert.deepEqual(
    legend.map((row) => row.key),
    ["sidewalk", "3"],
  );
  assert.equal(legend[0].short, "Sidewalk");
});

test("the concrete sidewalk is the same with the accessibility switch on", () => {
  setAccessibility(true);
  try {
    assert.equal(spanClass({ ...span(0, 100, 4), sidewalk: true }).color, ROUTE_SIDEWALK.color);
  } finally {
    setAccessibility(false);
  }
});
