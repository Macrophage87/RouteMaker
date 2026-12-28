// The zoomed-out look (2026-12-27, the owner: "this keeps looking like a jumbled mess"; he chose "Yes, both parts" on the
// pictures): below z13.5 a calm way is one line, and the main trails and protected lanes lead. Each test asks what is
// drawn of a way at a zoom, from the layers the map is given, on the light and the dark map.
import { test } from "node:test";
import assert from "node:assert/strict";
import * as spec from "@maplibre/maplibre-gl-style-spec";
import { flavourColours } from "./lib/mapFlavour.ts";
import { LIGHT } from "./testSupport/lightColours.ts";
import { VISIONS, deltaE2000, simulate } from "./testSupport/colourVision.ts";
import { outerAt, paintAt } from "./testSupport/paintAt.ts";
import {
  DARK_MAP,
  FAR_MAX_ZOOM,
  FAR_PROTECTED_LIGHT,
  FACILITIES,
  FAINT,
  PALETTES,
  contrastRatio,
  setAccessibility,
  setDarkMap,
  setRoutableMtb,
  setShown,
  showAllOnMap,
  stressOverlayLayers,
} from "./stressStyle.js";

type Props = Record<string, unknown>;
type Layer = { id: string; paint: Props; layout?: Props; filter: unknown; minzoom?: number; maxzoom?: number };
type Drawn = { id: string; color: unknown; width: number; opacity: number; dash: unknown };

const [PATH, PROTECTED] = FACILITIES as Array<{ color: string; darkColor: string }>;
const FAR = [10, 11, 12, 13, 13.4];

/** The lines drawn of a way at a zoom, bottom first. A value that differs by way is read as the map reads it, at the tile's whole zoom. */
function drawn(props: Props, zoom: number, when?: string): Drawn[] {
  const at = Math.floor(zoom);
  return (stressOverlayLayers("s", when) as Layer[])
    .filter((l) => /^(stress|facility)-/.test(l.id) && zoom >= (l.minzoom ?? 0) && zoom < (l.maxzoom ?? 24))
    .filter((l) => spec.featureFilter(l.filter as never, l.id).filter({ zoom: at } as never, { type: 2, properties: props, geometry: [] } as never))
    .map((l) => ({
      id: l.id,
      color: paintAt(l, "line-color", props, at),
      width: l.id.endsWith("-far") && l.id.startsWith("facility") ? (paintAt(l, "line-width", props, zoom) as number) : outerAt(l, props, at),
      opacity: (paintAt(l, "line-opacity", props, at) as number | undefined) ?? 1,
      dash: l.paint["line-dasharray"],
    }))
    .filter((l) => l.opacity > 0 && l.color !== "rgba(0, 0, 0, 0)" && (l.color as { a?: number }).a !== 0);
}

const onDark = (dark: boolean, run: () => void) => {
  setDarkMap(dark);
  try {
    run();
  } finally {
    setDarkMap(false);
  }
};
const channel = (hex: string, i: number) => parseInt(hex.slice(1 + 2 * i, 3 + 2 * i), 16);
const over = (hex: string, alpha: number, ground: string) =>
  `#${[0, 1, 2].map((i) => Math.round(channel(hex, i) * alpha + channel(ground, i) * (1 - alpha)).toString(16).padStart(2, "0")).join("")}`;
const grounds = (dark: boolean, keys = ["earth", "park_a", "park_b", "wood_a", "water"]) => {
  const colors = (dark ? flavourColours("dark") : LIGHT) as unknown as Record<string, string>;
  return keys.map((k) => colors[k]);
};

const TRAIL = { tier: 1, facility: "path", trail: true };
const MAIN: Array<[string, Props, string?]> = [
  ["named", { ...TRAIL, unpaved: false, trail_name: "Metropolitan Branch Trail" }],
  ["named, gravel", { ...TRAIL, unpaved: true, trail_name: "C&O Canal Towpath" }],
  ["named, half step", { ...TRAIL, half: true, trail_name: "W&OD Trail" }],
  ["with known bike traffic", { ...TRAIL, unpaved: false, popular: 1 }],
  ["marked main by a later map build", { ...TRAIL, overview: 4, main: true }],
  ["a road closed to cars now", { tier: 3, facility: "none", car_free: "weekend" }, "weekend"],
];
const LANE = { tier: 2, facility: "protected", dense: true };

for (const dark of [false, true]) {
  test(`${dark ? "dark" : "light"} map: a main path is one solid violet line below z13.5, whatever its surface or level, and has its rails and level from there`, () =>
    onDark(dark, () => {
      for (const [name, props, when] of MAIN) {
        for (const zoom of FAR) {
          const lines = drawn(props, zoom, when);
          assert.equal(lines.length, 1, `${name} z${zoom}: ${lines.map((l) => l.id)}`);
          assert.deepEqual([lines[0].color, lines[0].opacity, lines[0].dash], [dark ? PATH.darkColor : PATH.color, 1, undefined], name);
        }
        assert.ok(drawn(props, FAR_MAX_ZOOM, when).every((l) => !l.id.endsWith("-far")));
        assert.ok(drawn(props, FAR_MAX_ZOOM, when).length >= 2, `${name}: its level shows again`);
      }
    }));

  test(`${dark ? "dark" : "light"} map: a protected lane is one solid line, 3:1 on the land, and a trail is 1.4 times as wide or more`, () =>
    onDark(dark, () => {
      for (const zoom of FAR) {
        const [lane, ...rest] = drawn(LANE, zoom);
        assert.deepEqual([rest.length, lane.opacity, lane.dash], [0, 1, undefined], `z${zoom}`);
        for (const ground of grounds(dark)) assert.ok(contrastRatio(lane.color as string, ground) >= 3, `${lane.color} on ${ground}`);
        const [trail] = drawn(MAIN[0][1], zoom);
        assert.ok(trail.width >= 1.4 * lane.width - 1e-9, `z${zoom}: ${trail.width} against ${lane.width}`);
      }
      assert.equal(drawn(LANE, 11)[0].width, 2.75);
      assert.equal(drawn(MAIN[0][1], 11)[0].width, 3.85);
    }));

  test(`${dark ? "dark" : "light"} map: the ways that only fill in are thin, with no edge or rail, and 3:1 on the land`, () =>
    onDark(dark, () => {
      const quiet: Array<[string, Props]> = [
        ["a neighborhood path", { ...TRAIL, unpaved: false, overview: 4 }],
        ["a path of unknown surface", { ...TRAIL, overview: 4 }],
        ["a dirt path", { ...TRAIL, unpaved: true, rough: true, overview: 4 }],
        ["a gravel path", { ...TRAIL, tier: 2, unpaved: true, overview: 4 }],
        ["a plain street outside a city grid", { tier: 1, facility: "none" }],
        ["a second-rank popular street", { tier: 2, facility: "lane", popular: 2, dense: true }],
        ["a street that only joins", { tier: 2, facility: "none", overview: 1, dense: true }],
      ];
      const land = grounds(dark, ["earth"])[0];
      for (const [name, props] of quiet) {
        for (const zoom of [12, 13]) {
          const lines = drawn(props, zoom);
          assert.equal(lines.length, 1, `${name}: ${lines.map((l) => l.id)}`);
          assert.ok(lines[0].width >= 1 && lines[0].width < 2, `${name}: ${lines[0].width} px`);
          assert.ok(contrastRatio(lines[0].color as string, land) >= 3, `${name}: ${lines[0].color}`);
        }
        assert.ok(drawn(props, FAR_MAX_ZOOM).length >= 2, `${name}: edge back at z13.5`);
      }
    }));
}

test("a main way that is a stray bit at its zoom, an orphan in the tile, is not drawn below z13.5", () => {
  for (const zoom of [12, 13]) {
    assert.deepEqual(drawn({ ...TRAIL, main: true, overview: 2 }, zoom), []);
    assert.equal(drawn({ ...TRAIL, main: true }, zoom)[0].id, "facility-path-far", "one marked first at z12 or z13 is a main path there");
  }
});

test("in Mountain Bike a trail to ride keeps its full width below z13.5, not a minor path's", () => {
  setRoutableMtb(2);
  try {
    const trail = { ...TRAIL, unpaved: true, mtb: true, mtb_level: 1, overview: 4 };
    const width = (props: Props) => Math.max(...drawn(props, 12).filter((l) => l.id === "stress-far").map((l) => l.width));
    assert.ok(width(trail) > 1.5 * width({ ...TRAIL, unpaved: true, overview: 4 }));
  } finally {
    setRoutableMtb(null);
  }
});

test("a calm street that leads keeps its full width and level color: an edge on the light map, none on the dark, no dashes", () => {
  for (const tier of [1, 2] as const) {
    const street = { tier, facility: "none", popular: 3, dense: true };
    const light = drawn(street, 12);
    assert.deepEqual(light.map((l) => l.color), [PALETTES.twotone[tier].casing, PALETTES.twotone[tier].color]);
    assert.ok(light[0].width - light[1].width >= 2);
    onDark(true, () => {
      const lines = drawn(street, 12);
      assert.deepEqual(lines.map((l) => [l.color, l.dash]), [[PALETTES.twotone[tier].color, undefined]]);
      for (const ground of grounds(true)) assert.ok(contrastRatio(lines[0].color as string, ground) >= 3);
    });
  }
});

test("the light map's protected lane is told from LTS 2, from a thin path and from a trail, better than its rail's own shade", () => {
  const thin = drawn({ ...TRAIL, overview: 4 }, 12)[0].color as string;
  const apart = (a: string, b: string) => deltaE2000(a, b);
  assert.ok(apart(FAR_PROTECTED_LIGHT, thin) >= 15 && apart(FAR_PROTECTED_LIGHT, thin) > apart(PROTECTED.color, thin) + 5);
  assert.ok(apart(FAR_PROTECTED_LIGHT, PALETTES.twotone[2].casing) >= 10);
  for (const vision of VISIONS) {
    assert.ok(apart(simulate(FAR_PROTECTED_LIGHT, vision), simulate(PALETTES.twotone[2].color, vision)) >= 10, `LTS 2, ${vision}`);
    assert.ok(apart(simulate(FAR_PROTECTED_LIGHT, vision), simulate(PATH.color, vision)) >= 10, `a trail, ${vision}`);
  }
});

test("a quiet busy street fades but keeps a dark (or light) edge 3:1 on every ground, as a faint road must", () => {
  for (const dark of [false, true]) {
    onDark(dark, () => {
      for (const tier of [3, 4, 5]) {
        const line = (props: Props) => drawn({ tier, facility: "none", ...props }, 12);
        const [plain, corridor] = [line({}), line({ popular: 3 })];
        assert.equal(plain.length, 2);
        assert.ok(plain[1].width < corridor[1].width && plain[1].opacity < FAINT.opacity && corridor[1].opacity === FAINT.opacity);
        for (const ground of [...grounds(dark), ...(dark ? [DARK_MAP.topSurface] : [])]) {
          assert.ok(contrastRatio(over(plain[0].color as string, plain[0].opacity, ground), ground) >= 3, `LTS ${tier} on ${ground}`);
        }
        assert.deepEqual(drawn({ tier, facility: "none" }, 14), drawn({ tier, facility: "none", popular: 3 }, 14), "full from z14");
      }
    });
  }
});

test("painted-lane dots start at z13.5, on calm and busy streets", () => {
  for (const tier of [2, 3]) {
    const dots = (zoom: number) => drawn({ tier, facility: "lane" }, zoom).some((l) => l.id.startsWith("facility-lane"));
    assert.deepEqual([12, 13.4, 13.5].map(dots), [false, false, true]);
  }
});

test("low vision: with the accessibility switch nothing of the zoomed-out look draws, and rails, edges and dots start where they did", () => {
  setAccessibility(true, { remember: false });
  try {
    for (const zoom of FAR) {
      assert.deepEqual(drawn(MAIN[0][1], zoom).map((l) => l.id), ["facility-path", "stress-casing-1", "stress-1"]);
      assert.deepEqual(drawn(LANE, zoom).map((l) => l.id), ["facility-protected", "stress-casing-2", "stress-gap-2", "stress-2"]);
    }
    assert.ok(drawn({ tier: 2, facility: "lane" }, 12).some((l) => l.id === "facility-lane"));
    assert.deepEqual(drawn({ tier: 3 }, 12).map((l) => l.opacity), [FAINT.edgeOpacity, FAINT.opacity]);
  } finally {
    setAccessibility(false, { remember: false });
  }
});

test("the map key fades the one line too: paths off, a trail is faint and a protected lane is not", () => {
  const before = drawn(LANE, 12);
  setShown("facilities", "path", false);
  try {
    assert.ok(drawn(MAIN[0][1], 12)[0].opacity < 0.5);
    assert.deepEqual(drawn(LANE, 12), before);
    showAllOnMap();
    setShown("levels", 2, false);
    assert.ok(drawn({ tier: 2, popular: 3 }, 12).every((l) => l.opacity < 0.5));
    assert.ok(drawn({ tier: 1, popular: 3 }, 12).every((l) => l.opacity === 1));
  } finally {
    showAllOnMap();
  }
});
