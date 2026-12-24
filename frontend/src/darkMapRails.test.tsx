// The owner, 2026-12-24 ("I like all of these", and accessibility "heavily considered"): on the dark map a path's rail
// shows, LTS 4 does not read as a closed road, and the map key, the facility bar and the ride-ahead graph follow the map.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { closeIn, DARK_MAP, FACILITIES, PALETTES, contrastRatio, currentTiers, facilityColour, setAccessibility, setDarkMap, stressOverlayLayers, tiersFor } from "./stressStyle.js";
import { StressLegend } from "./lib/stressLegend.ts";
import { FacilityBreakdown } from "./FacilityBreakdown.tsx";
import type { RouteResponse } from "./lib/api.ts";
import { facilityRows } from "./lib/facilityBar.ts";
import { facilityStretches } from "./lib/aheadGraph.ts";
import { ROUTE_BLUE_DARK_MAP } from "./lib/routeColours.ts";
import { setStressPalette } from "./lib/mapGlue.ts";
import { CLOSED_RED } from "./lib/closureMap.ts";
import { VISIONS, deltaE2000, simulate } from "./testSupport/colourVision.ts";
import { render } from "./testSupport/render.ts";

const [PATH, PROTECTED, PAINTED] = FACILITIES as Array<{ facility: string; color: string; darkColor?: string; rail: number; dash: number[] | null }>;
const worst = (a: string, b: string) => Math.min(...VISIONS.map((v) => deltaE2000(simulate(a, v), simulate(b, v))));

afterEach(() => {
  setDarkMap(false);
  setAccessibility(false, { remember: false });
});

test("the path rail on the dark map: 3:1 and more on its lightest road, apart from its neighbours in every colour vision", (t) => {
  const rail = PATH.darkColor!;
  assert.ok(contrastRatio(rail, DARK_MAP.topSurface) >= 3);
  // The route's blue and the protected cyan leave no violet 10 clear of both (9.4 the best found): the second cue is held below.
  for (const [name, colour, floor] of [
    ["route", ROUTE_BLUE_DARK_MAP, 9],
    ["protected", PROTECTED.darkColor!, 8.5],
    ["painted", PAINTED.color, 10],
    ["Avoid", PALETTES.twotone[5].color, 10],
    ["LTS 1", PALETTES.twotone[1].color, 10],
  ] as const) {
    const d = worst(rail, colour);
    t.diagnostic(`${name} ${d.toFixed(1)}`);
    assert.ok(d >= floor, `${name}: ${d.toFixed(1)}`);
  }
  assert.equal(PATH.dash, null, "solid, where the protected rail is blocks");
  assert.ok(PROTECTED.dash && PROTECTED.rail > PATH.rail);
});

test("LTS 4 on the dark map: its edge is no closure's white, is 3:1 on the map and from the line inside it, and shows in the key's gaps", () => {
  for (const strong of [false, true]) {
    const lts4 = tiersFor("twotone", strong, true)[3];
    assert.equal(lts4.casing, DARK_MAP.redCasing);
    assert.equal(lts4.gap, lts4.casing);
    assert.equal(lts4.half!.ring, DARK_MAP.redCasing);
    assert.ok(contrastRatio(lts4.casing, DARK_MAP.topSurface) >= 3);
    assert.ok(contrastRatio(lts4.casing, lts4.color) >= 3);
    // A closed stretch is a solid red on white: the edges differ in every colour vision, and in grey (1.5:1).
    assert.ok(worst(lts4.casing, "#ffffff") >= 10);
    assert.ok(contrastRatio(lts4.casing, "#ffffff") >= 1.5);
    assert.notEqual(lts4.color, CLOSED_RED);
    assert.ok(lts4.dash, "and LTS 4 has gaps");
    // LTS 2 keeps its own gap colour under its edge.
    assert.equal(tiersFor("twotone", strong, true)[1].gap, PALETTES.twotone[2].gap);
  }
});

test("the map key's facility swatches turn with the map while it is open", async () => {
  const page = await render(<StressLegend facilities={new Set(["path", "protected", "lane"])} zoom={14} shown />);
  const strokes = () => new Set([...page.container.querySelectorAll("line")].map((l) => l.getAttribute("stroke")));
  assert.ok(strokes().has(PATH.color) && !strokes().has(PATH.darkColor!));
  await act(async () => setDarkMap(true));
  assert.ok(strokes().has(PATH.darkColor!) && strokes().has(PROTECTED.darkColor!));
  assert.ok(!strokes().has(PATH.color) && !strokes().has(PROTECTED.color));
  // Each rail is 3:1 from what the swatch draws between the pair.
  const middle = [...page.container.querySelectorAll("svg")].find((svg) => svg.querySelector("line")?.getAttribute("stroke") === PATH.darkColor)!.querySelectorAll("line")[1].getAttribute("stroke")!;
  for (const rail of [PATH, PROTECTED]) assert.ok(contrastRatio(rail.darkColor!, middle) >= 3, rail.facility);
  await act(async () => setDarkMap(false));
  assert.ok(strokes().has(PATH.color));
});

test("the facility bar and the ride-ahead graph use the rail colours of the map in use", () => {
  const colours = () => [
    ...facilityRows({ path: 100, protected: 100, lane: 100, none: 0 }).slice(0, 3).map((r) => r.color),
    ...facilityStretches([{ from_m: 0, to_m: 100, tier: 1, facility: "path" }], { fromM: 0, toM: 100 }).map((s) => s.color),
  ];
  assert.deepEqual(colours(), [PATH.color, PROTECTED.color, PAINTED.color, PATH.color]);
  setDarkMap(true);
  assert.deepEqual(colours(), [PATH, PROTECTED, PAINTED, PATH].map((f) => facilityColour(f)));
  assert.equal(colours()[0], PATH.darkColor);
});

test("the route's facility bar turns with the map, and each row's swatch is its bar's colour or the route's own mark", async () => {
  const route = { facility_m: { path: 100, protected: 100, lane: 100, none: 100 } } as unknown as RouteResponse;
  const page = await render(<FacilityBreakdown route={route} part="figures" />);
  const seg = (key: string) => page.container.querySelector<HTMLElement>(`.stress-bar .facility-seg-${key}`)!.style.backgroundColor;
  const light = [seg("path"), seg("protected")];
  assert.ok(page.container.querySelector(".route-lane-protected"), "the light map's rail is the route's own mark");
  await act(async () => setDarkMap(true));
  const swatch = (key: string) => page.container.querySelector<HTMLElement>(`.swatch.facility-seg-${key}`)!.style.backgroundColor;
  assert.notDeepEqual([seg("path"), seg("protected")], light);
  assert.deepEqual([swatch("path"), swatch("protected")], [seg("path"), seg("protected")]);
});

test("2.5's edge stays an edge through every switch: palette, strength, light and dark", () => {
  const paint: Record<string, unknown> = {};
  const map = {
    getLayer: (id: string) => ({ id }),
    setPaintProperty: (id: string, name: string, value: unknown) => void (paint[`${id} ${name}`] = value),
    setLayoutProperty: () => {},
  };
  const id = "stress-half-outline-2";
  for (const [strong, dark] of [[false, false], [true, false], [true, true], [false, true], [false, false]]) {
    setAccessibility(strong, { remember: false });
    setDarkMap(dark);
    setStressPalette(map as never);
    const added = (stressOverlayLayers() as Array<{ id: string; paint: Record<string, unknown> }>).find((l) => l.id === id)!.paint;
    for (const name of ["line-color", "line-width", "line-gap-width", "line-dasharray"]) assert.deepEqual(paint[`${id} ${name}`], added[name], `${strong} ${dark} ${name}`);
    // The switch's palette dashes 2.5, its edge under the dash alone; the default's leaves LTS 2's line open.
    assert.deepEqual(added["line-gap-width"], closeIn(strong ? 0 : currentTiers()[1].width));
  }
});
