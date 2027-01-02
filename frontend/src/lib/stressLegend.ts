/**
 * What the stress legend says about zoom: what the overlay draws at the zoom
 * the map is at. The owner, 2026-09-28: "It looks way too busy zoomed out
 * though." and "Zoomed out just show the trails." - so below
 * `STRESS_ZOOMS.quiet` the tiles carry only the long traffic-free paths, and the
 * legend says why the roads have no stress lines there (core/stress_tiles.py);
 * from it every road, the busy ones and the quiet streets (73, 76, 77, 78). Zoom 12-13
 * was a "where to ride" layer with no busy road (OWNER-DECISIONS 391) until the owner,
 * 2026-10-17: "Show traffic stress a couple more zoom levels up", then, of the busy
 * roads and every street, "Both from 12".
 * Written with createElement so a test renders it (as pointsList.ts).
 */
import { Bullets } from "./bullets.ts";
import { createElement as h, Fragment, useEffect, useId, useRef, useState, type MouseEvent, type ReactElement, type ReactNode } from "react";
import { t, tEs } from "./i18n.ts";
import { STRESS_ZOOMS } from "./mapStyle.ts";
import { METRES_PER_MILE, formatDistance } from "./format.ts";
import {
  ALLEY_MIN_ZOOM,
  BESIDE_ROAD_MIN_ZOOM,
  DARK_MAP,
  FACILITIES,
  darkMapOn,
  facilityColour,
  FAR_MAX_ZOOM,
  farLine,
  LEGEND_SWATCH_PX,
  MTB_TRAILS_ROUTABLE,
  MTB_TRAIL,
  MTB_ATV_EDGE,
  MTB_HALO,
  MTB_LEVELS,
  MTB_MIN_ZOOM,
  HALF_STEP_MIN_ZOOM,
  SOLID_MIN_ZOOM,
  CITY_LADDER,
  UNKNOWN_SURFACE_DASH,
  UNPAVED_DASH,
  accessibilityOn,
  anyFaded,
  currentTiers,
  halfStep,
  mtbTrailPaint,
  mtbTrailHaloPaint,
  MTB_SIGN,
  mtbSignSize,
  mtbLevelPaint,
  legendWidths,
  LONG_TRAILS_MAX_ZOOM,
  SPINE_WIDTHS,
  MTB_UNRATED_KEY,
  setShown,
  showAllIn,
  showOnly,
  unpavedWidth,
} from "../stressStyle.js";
import { useHighStressLanes, useMapLevelFilter, useMtbTrails, useStressStyle } from "../useStressStyle.ts";
import { isPlainClick, rememberPlanForPage, tabSession } from "./signIn.ts";
import { STEP_WORDS, ratingWords } from "./stepWords.ts";

/**
 * The one phrase for what the map shows zoomed out, wherever the legend says
 * it (review of round 1: it had three names for one thing). Since
 * OWNER-DECISIONS 375, 377 and 378 that is the long-distance ones only: the
 * paths on regional or national bike routes, the long named trails, and the
 * roads closed to cars at set times; and, since 2026-12-31, the country roads (core/stress_tiles.py
 * rural_roads). It says which, because a rider who cannot
 * see the map cannot tell a trail left out from a trail that is not there
 * (accessibility review SF3, spec review SF2 of ZOOMED-TRAILS).
 */
export const ZOOMED_OUT = tEs(
  "Zoomed out, only long-distance trails show: regional or national bike routes, long named trails, and roads closed to cars at set times. Country roads: from zoom 10 or 11.",
);

/**
 * The run a named paved trail needs to show at z11 and at z10, in miles
 * (`pipeline.schema.Z11_PAVED_RUN_MI` and `Z10_PAVED_RUN_MI`, OWNER-DECISIONS 375
 * and 380; tests/test_stress_tiles.py holds them equal).
 */
export const PAVED_RUN_MI = { 11: 2.5, 10: 5 };

/**
 * OWNER-DECISIONS 452a: the mountain-bike trails draw in a look of their own that says they are not
 * used for routes (stressStyle.js, MTB_TRAIL), and the legend says so in words in a row of its own,
 * so a rider who cannot see the map knows what the brown line with ring signs on a white edge is. The row's name and words;
 * null once they are routable (a future mountain-bike mode, MTB_TRAILS_ROUTABLE). Gravel, Mountain Goat and
 * Mountain Bike route on them, the rated ones too since the owner's choice of 2026-10-19 ("Rated, MTB and Gravel").
 */
export const MTB_LEGEND: { short: string; label: string } | null = MTB_TRAILS_ROUTABLE
  ? null
  : { short: tEs("Unrated"), label: tEs("Brown ring. Off-road ride types.") };

type MtbLevel = (typeof MTB_LEVELS)[number];

/**
 * OWNER-DECISIONS 456: a rated mountain-bike trail's row, one a level, naming the level in words (its number
 * and colour), what it is on the two scales, and its pattern, so the colour is never the only cue. The row's
 * name is the road panel's wording (core/segment_info.py, mtb_level_words): "Level 2 (blue)". In few words (the owner,
 * 2026-12-16: "try using fewer words"): the scale, the pattern, who routes on it.
 */
export function mtbLevelLegend(shape: MtbLevel): { short: string; label: string } {
  const who = shape.level <= OFFROAD_MAX_LEVEL ? tEs("Off-road ride types.") : tEs("Mountain Bike only.");
  return {
    short: tEs("Level {level} ({color})", { level: shape.level, color: tEs(shape.name) }),
    label: `${tEs(shape.scale)}, ${tEs(shape.pattern)}. ${who}`,
  };
}

/** The hardest level Gravel and Mountain Goat ride (routemaker/singletrack.py OFFROAD_MAX_LEVEL; the owner, 2026-10-19). */
export const OFFROAD_MAX_LEVEL = 1;

/** Where the paths and trails the long-distance rule leaves out come back (STRESS_ZOOMS.quiet). */
export function everyTrailFrom(quiet: number): string {
  return tEs(
    "Every other path and trail: from zoom {quiet}. Mountain-bike trails: from zoom {mtb} with their layer on, and at every zoom in Mountain Bike. Tap a trail marker to zoom in.",
    { quiet, mtb: MTB_MIN_ZOOM },
  );
}

/** A planned route is drawn whole at every zoom (OWNER-DECISIONS 391). */
export const ROUTE_AT_EVERY_ZOOM = tEs("Your route shows its busy stretches and junction warnings at every zoom.");

/**
 * Roads closed to cars (the owner, 2026-09-29: "One note: Car-free roads
 * should be regarded the same as an off-road path on a map."), and those
 * closed at set times, which follow the ride time chosen ("Path on weekends
 * only").
 */
export const CAR_FREE_NOTE = tEs(
  "Roads closed to cars show as traffic-free paths. Those closed at set times, such as Sligo Creek Parkway on weekends, do too when that ride time is chosen.",
);

/** The notice for the zoom the map is at, when the overlay is shown; null when there is none. */
export function stressZoomNotice(zoom: number | null, shown: boolean): string | null {
  if (zoom === null || !shown) return null;
  if (zoom < STRESS_ZOOMS.min) return tEs("Zoom in for trails and traffic stress.");
  if (zoom < STRESS_ZOOMS.quiet) return `${tEs("Zoom in for more trails, and traffic stress on every road.")} ${ZOOMED_OUT}`;
  return null;
}

/**
 * Sidewalks are left to the route (the owner, 2026-11-30: "Sidewalks should generally only be shown when routed on";
 * stressStyle.js hiddenSidewalk).
 */
export const SIDEWALKS_NOTE = tEs("Most sidewalks: only on a route that rides them, or as the only link between trails.");

/** The standing note on what is drawn at which zoom. */
export function stressZoomHint(zoom: number | null): string {
  const { min, quiet } = STRESS_ZOOMS;
  const parts = [
    ZOOMED_OUT,
    tEs("Named paved trails: at zoom 11 if {short} or longer, farther out if {long}. Unpaved ones need a longer run, or a regional bike route.", {
      short: formatDistance(PAVED_RUN_MI[11] * METRES_PER_MILE),
      long: formatDistance(PAVED_RUN_MI[10] * METRES_PER_MILE),
    }),
    tEs("Below zoom {zoom}: only named trails and the main corridors.", { zoom: LONG_TRAILS_MAX_ZOOM }),
    ROUTE_AT_EVERY_ZOOM,
    everyTrailFrom(quiet),
    tEs("Other busy roads (LTS 3 and up), quiet streets and footways: from zoom {quiet}, busy roads faint until zoom {solid}.", { quiet, solid: SOLID_MIN_ZOOM }),
    tEs("In dense cities, zoom {zoom}: paths, protected lanes, popular corridors, long calm streets and their links.", { zoom: CITY_LADDER.major }),
    tEs("In dense cities, zoom {zoom}: streets with painted lanes.", { zoom: CITY_LADDER.lane }),
    tEs("In dense cities, zoom {zoom}: every other street and path.", { zoom: CITY_LADDER.street }),
    SIDEWALKS_NOTE,
    tEs("A busy road beside its bike lane or path: from zoom {zoom}, faint.", { zoom: BESIDE_ROAD_MIN_ZOOM }),
    tEs("Alleys: from zoom {zoom}, faint.", { zoom: ALLEY_MIN_ZOOM }),
    accessibilityOn() ? "" : tEs("Bike lane edges and surface marks: from zoom {zoom}.", { zoom: FAR_MAX_ZOOM }),
    tEs("Not marked: expressways and other roads closed to bikes, and streets with no stress rating."),
    tEs("Not drawn: most roads inside cemeteries, parking lots, military bases, airports, secure sites and gated communities."),
    tEs("Below zoom {zoom}: only national bike routes.", { zoom: min }),
    zoom === null ? "" : tEs("The map is at zoom {zoom}.", { zoom: Math.floor(zoom) }),
  ];
  return parts.filter(Boolean).join(" ");
}

/** The link text of the disclosure the sidebar's Map layers sheet puts the zoom explanations behind (OWNER-DECISIONS 312). */
export const ZOOM_LEVELS_LINK = tEs("What each zoom level shows");

export function StressZoomNotes({
  zoom,
  shown,
  folded = false,
}: {
  zoom: number | null;
  shown: boolean;
  /**
   * The sidebar's Map layers sheet: the notice for the zoom the map is at stays in view (it says why the
   * map looks empty), and the standing explanations are behind "What each zoom level shows".
   */
  folded?: boolean;
}): ReactElement {
  const notice = stressZoomNotice(zoom, shown);
  const noticeEl = notice && h("p", { className: "notice", role: "status" }, notice);
  const hint = h(Bullets, { className: "hint", text: `${stressZoomHint(zoom)} ${CAR_FREE_NOTE}` });
  if (folded) {
    return h(
      Fragment,
      null,
      noticeEl,
      h("details", { className: "fold zoom-notes" }, h("summary", null, ZOOM_LEVELS_LINK), h("div", { className: "fold-body" }, hint)),
    );
  }
  return h(Fragment, null, noticeEl, hint);
}

// ---- The legend itself (moved out of App.tsx so a test renders it) ----------

/** The legend's first line: what "LTS" is, said once in plain words (the a11y review's N2), to 4.5 as its rows go (2026-10-30). */
export const LTS_MEANS = tEs("LTS: Level of Traffic Stress, 1 (calmest) to 4.5. Avoid: legal, best avoided.");

/**
 * The rider-facing page on how the ratings work (OWNER-DECISIONS 461: "Something that can be
 * linked to on the website"), a static page in public/ served at this path by both edges
 * (Caddyfile, deploy/beta/nginx-routemaker.conf.template). Opens in the same tab.
 */
export const STRESS_PAGE = "/about/stress.html";
/**
 * The link's words, visible and its whole accessible name: no hidden part, which iOS VoiceOver
 * can read as a second swipe stop (the accessibility review's N8).
 */
export const STRESS_PAGE_TEXT = tEs("How stress ratings work");

/**
 * The hub of the rider-facing documentation (the owner, 2026-10-19: "a full set of documentation
 * ... linked within the app"): how ratings, ride types and closures work, the architecture and the
 * acknowledgements, static pages in public/about/ beside STRESS_PAGE. Settings links to it, once.
 */
export const DOCS_PAGE = "/about/how-it-works.html";
export const DOCS_PAGE_TEXT = t("How RouteMaker works");

/**
 * The link to DOCS_PAGE, at the end of Settings. Like StressPageLink it keeps the plan for the
 * page's "Back to the map" links.
 */
export function DocsPageLink(): ReactElement {
  return h(
    "p",
    { className: "hint docs-page-link" },
    h("a", { href: DOCS_PAGE, onClick: (e) => isPlainClick(e) && rememberPlanForPage(tabSession(), window.location.hash) }, DOCS_PAGE_TEXT),
  );
}

/**
 * The link to STRESS_PAGE, as the legend and the road panel show it. Following it keeps the
 * plan for the page's "Back to the map" links, which go to a bare "/" (`rememberPlanForPage`).
 */
export function StressPageLink({ className }: { className?: string }): ReactElement {
  return h(
    "p",
    { className: `hint stress-page-link${className ? ` ${className}` : ""}` },
    h("a", { href: STRESS_PAGE, onClick: (e) => isPlainClick(e) && rememberPlanForPage(tabSession(), window.location.hash) }, STRESS_PAGE_TEXT),
  );
}

/**
 * The surface rows' words, a few each (the owner, 2026-12-16: "try using fewer words"); the help pages keep the detail
 * (stress.html's Surface, using.html's Traffic stress; docs/generator/stress.py and using.py), and the road panel names a way's own surface.
 * The unpaved (dirt) row: dirt, grass or another natural surface, or a rutted track.
 */
export const UNPAVED_LEGEND = tEs("Brown; darker = busier");

/** The gravel row (the owner, 2026-10-21: "Maybe make natural surface trails brown and gravel grey?"; stressStyle.js GRAVEL_PALETTES). */
export const GRAVEL_LEGEND = tEs("Grey; darker = busier");

/**
 * The surface-unknown line's entry (OWNER-DECISIONS 376, A): what it is, in words. A park path or trail away from roads
 * with no surface in OpenStreetMap; one beside a road, or built for bicycles, shows as paved.
 */
export const UNKNOWN_SURFACE_LEGEND = tEs("Paved or unpaved");

/**
 * The bike-facility legend's line, with the lane switch's state: painted lanes on LTS 4 and above (Avoid too) are
 * hidden unless "Show bike lanes on high-stress roads" (HIGH_STRESS_LANES_LABEL) is on.
 */
export function facilityLegendHint(showHighLanes: boolean): string {
  return showHighLanes ? "" : tEs("Painted lanes on LTS 4+ hidden unless switched on.");
}

/** The None row's words: a street with sharrows counts as one with no bike facility. */
export const NONE_FACILITY_LEGEND = tEs("Mixed traffic, sharrows too");

/** The swatch's drawing: its line runs from x 2 for LEGEND_SWATCH_PX. */
const X1 = 2;
const X2 = X1 + LEGEND_SWATCH_PX;
const SVG_WIDTH = X2 + 2;

type Tier = ReturnType<typeof currentTiers>[number];

/** A dash in line widths as an SVG dash array in pixels, or undefined for a solid line. */
export function dashPx(dash: readonly number[] | null | undefined, width: number): string | undefined {
  return dash ? dash.map((d) => d * width).join(" ") : undefined;
}

const line = (y: number, stroke: string, strokeWidth: number, strokeDasharray?: string) =>
  h("line", { x1: X1, y1: y, x2: X2, y2: y, stroke, strokeWidth, strokeDasharray });

type Widths = { line: number; casing: number; ring?: number };
type Pen = (stroke: string, strokeWidth: number, dash?: readonly number[] | null, unit?: number) => ReactElement;

/** Draws a level's lines from `x1` to `x2`; with `centred`, a dash's gap (or its dot, or a sparse block) falls in the middle, so a half swatch shows it. */
const pen = (x1: number, x2: number, centred = false): Pen => (stroke, strokeWidth, dash, unit = strokeWidth) => {
  const [on, off, dot] = dash ?? [];
  const middle = dot ? on + off + dot / 2 : off > on ? on / 2 : on + off / 2;
  return h("line", { x1, y1: 6, x2, y2: 6, stroke, strokeWidth, strokeDasharray: dashPx(dash, unit), strokeDashoffset: centred && dash ? middle * unit - (x2 - x1) / 2 : undefined });
};
const wholePen = pen(X1, X2);

const levelSvg = (className: string | undefined, ...lines: (ReactElement | null)[]) => h("svg", { width: SVG_WIDTH, height: 12, "aria-hidden": "true", className }, ...lines);

function tierLines(tier: Tier, widths: Widths, draw: Pen) {
  // The ring outside the casing (371): the map's near-black one, or the legend's own (Avoid's grey).
  const ring = tier.ring ?? tier.legendRing;
  return [
    ring ? draw(ring, widths.ring ?? widths.casing + 2) : null,
    draw(tier.casing, widths.casing),
    tier.dash ? draw(tier.gap ?? tier.casing, widths.line) : null,
    draw(tier.color, widths.line, tier.dash),
  ];
}

function halfStepLines(tier: Tier, widths: Widths, draw: Pen) {
  const half = halfStep(tier.tier, currentTiers())!;
  if (half.solid) {
    return [
      half.ring ? draw(half.ring, widths.casing + 2) : null,
      draw(half.outline, widths.casing),
      tier.dash ? draw(half.gap ?? half.outline, widths.line) : null,
      draw(half.color, widths.line, tier.dash),
    ];
  }
  return [
    ...tierLines(tier, widths, draw),
    half.outline ? draw(half.outline, widths.line + 2, half.dash, widths.line) : null,
    draw(half.color, widths.line, half.dash),
  ];
}

/** A tier's swatch: its casing, its gap colour where it is dashed (OWNER-DECISIONS 356), then its line with its dash, at the map's widths. */
export function TierSwatch({ tier, widths }: { tier: Tier; widths: Widths }): ReactElement {
  return levelSvg(undefined, ...tierLines(tier, widths, wholePen));
}

/**
 * The half step above `tier`'s swatch (2026-10-30), as the map draws one from HALF_STEP_MIN_ZOOM: its own ring,
 * edge and line over its level's pattern, or in the colour-blind-friendly palette its level's swatch with the
 * next level's dash (and its outline, where it has one) over it.
 */
export function HalfStepSwatch({ tier, widths }: { tier: Tier; widths: Widths }): ReactElement {
  return levelSvg("half-step", ...halfStepLines(tier, widths, wholePen));
}

/** Go's swatch for a level and its half step (2026-12-24): the level on the left, the half step on the right, a small space between. */
function SplitSwatch({ tier, widths }: { tier: Tier; widths: Widths }): ReactElement {
  const length = LEGEND_SWATCH_PX / 2 - 2;
  return levelSvg("split-step", ...tierLines(tier, widths, pen(X1, X1 + length, true)), ...halfStepLines(tier, widths, pen(X2 - length, X2, true)));
}

/** What a half step's row says besides its words: the map shows it from street level only (below, as its level). */
export const HALF_STEP_ZOOM_NOTE = tEs("Half steps from zoom {zoom}; further out, as the level below.", { zoom: HALF_STEP_MIN_ZOOM });

/**
 * The unpaved swatch (OWNER-DECISIONS 302): the brown ramp, light to dark, one
 * stretch a tier from LTS 1 to Avoid, each on its unpaved casing at LTS 1's
 * widths, with the dotted mark over it in that casing.
 */
export function UnpavedSwatch({ tiers, widths, gravel = false }: { tiers: readonly Tier[]; widths: { line: number; casing: number }; gravel?: boolean }): ReactElement {
  const step = LEGEND_SWATCH_PX / tiers.length;
  const mark = unpavedWidth(tiers[0]);
  const seg = (i: number, stroke: string, strokeWidth: number, strokeDasharray?: string) =>
    h("line", { x1: X1 + i * step, y1: 6, x2: X1 + (i + 1) * step, y2: 6, stroke, strokeWidth, strokeDasharray });
  return h(
    "svg",
    { width: SVG_WIDTH, height: 12, "aria-hidden": "true", className: "unpaved-ramp" },
    ...tiers.map((tier, i) =>
      h(
        "g",
        { key: tier.tier },
        seg(i, gravel ? tier.gravelCasing : tier.unpavedCasing, widths.casing),
        seg(i, gravel ? tier.gravelColor : tier.unpavedColor, widths.line),
        seg(i, gravel ? tier.gravelCasing : tier.unpavedCasing, mark, dashPx(UNPAVED_DASH, mark)),
      ),
    ),
  );
}

/** The surface-unknown swatch: LTS 1's casing and line, both in short dashes of the same length (UNKNOWN_SURFACE_DASH), at the map's widths. */
export function UnknownSurfaceSwatch({ tier, widths }: { tier: Tier; widths: { line: number; casing: number } }): ReactElement {
  const on = dashPx(UNKNOWN_SURFACE_DASH, widths.line);
  return h(
    "svg",
    { width: SVG_WIDTH, height: 12, "aria-hidden": "true", className: "unknown-surface" },
    line(6, tier.casing, widths.casing, on),
    line(6, tier.color, widths.line, on),
  );
}

/** A trail sign's swatch height: the tallest sign (a diamond, outline included) at its size on the map. */
const signHeight = (strong: boolean) => Math.ceil((MTB_SIGN.diamond.px + 2 * MTB_SIGN.outline * Math.SQRT2) * mtbSignSize(strong));

/**
 * A trail sign (stressStyle.js MTB_SIGN) as the map draws it (lib/mtbSigns.ts), in SVG, centred at (`cx`, `cy`), at
 * its size on the map: its shape in its colour inside the white outline (`edge`: yellow on an ATV trail).
 */
export function sign(shape: string, colour: string, cx: number, cy: number, strong: boolean, edge: string = MTB_SIGN.outlineColor): ReactElement {
  const o = MTB_SIGN.outline;
  const outline = { stroke: edge, strokeWidth: 2 * o, strokeLinejoin: "miter" as const, paintOrder: "stroke" };
  const diamond = (x: number, r: number) => `${x},${-r} ${x + r},0 ${x},${r} ${x - r},0`;
  let parts: ReactElement[];
  if (shape === "circle") parts = [h("circle", { key: "s", r: MTB_SIGN.circle.px / 2, fill: colour, ...outline })];
  else if (shape === "square") {
    const side = MTB_SIGN.square.px;
    parts = [h("rect", { key: "s", x: -side / 2, y: -side / 2, width: side, height: side, fill: colour, ...outline })];
  } else if (shape === "diamond") parts = [h("polygon", { key: "s", points: diamond(0, MTB_SIGN.diamond.px / 2), fill: colour, ...outline })];
  else if (shape === "double-diamond") {
    const { px, gap } = MTB_SIGN["double-diamond"];
    // Both outlines first, then both fills, so the second diamond's outline does not cut into the first.
    const both = [-gap / 2, gap / 2].map((x) => diamond(x, px / 2));
    parts = [
      ...both.map((points, i) => h("polygon", { key: `o${i}`, points, fill: edge, ...outline })),
      ...both.map((points, i) => h("polygon", { key: `f${i}`, points, fill: colour })),
    ];
  } else {
    const { px, stroke } = MTB_SIGN.ring;
    parts = [
      h("circle", { key: "o", r: px / 2, fill: "none", stroke: edge, strokeWidth: stroke + 2 * o }),
      h("circle", { key: "s", r: px / 2, fill: "none", stroke: colour, strokeWidth: stroke }),
    ];
  }
  return h("g", { className: `mtb-sign mtb-sign-${shape}`, transform: `translate(${cx} ${cy}) scale(${mtbSignSize(strong)})` }, ...parts);
}

/**
 * The mountain-bike trail's swatch (452a): its white edge and solid brown line at the map's widths, on a strip of the base
 * map's earth colour, with its ring sign in the middle, as the map draws them, so they read in a dark panel too.
 * `atv`: the yellow edge of a trail shared with ATVs.
 */
export function MtbTrailSwatch({ strong, atv = false }: { strong: boolean; atv?: boolean }): ReactElement {
  const edge = atv ? MTB_ATV_EDGE : MTB_HALO.color;
  const paint = mtbTrailPaint(strong);
  const height = signHeight(strong);
  const y = height / 2;
  return h(
    "svg",
    { width: SVG_WIDTH, height, "aria-hidden": "true", className: "mtb-trail-swatch" },
    h("rect", { x: X1, y: y - 6, width: LEGEND_SWATCH_PX, height: 12, rx: 2, fill: MTB_TRAIL.legendGround }),
    line(y, edge, mtbTrailHaloPaint(strong)["line-width"]),
    line(y, paint["line-color"], paint["line-width"]),
    sign("ring", paint["line-color"], (X1 + X2) / 2, y, strong, edge),
  );
}

/**
 * A mountain-bike level's swatch (456): its white edge and solid line in its colour at the map's widths, on a strip of
 * the base map's earth colour, with its trail sign (a circle, square, diamond or double diamond) in the middle, as the
 * map draws them.
 */
export function MtbLevelSwatch({ shape, strong }: { shape: MtbLevel; strong: boolean }): ReactElement {
  const paint = mtbLevelPaint(shape.level, strong);
  const height = signHeight(strong);
  const y = height / 2;
  return h(
    "svg",
    { width: SVG_WIDTH, height, "aria-hidden": "true", className: `mtb-level-swatch mtb-level-swatch-${shape.level}` },
    h("rect", { x: X1, y: y - 6, width: LEGEND_SWATCH_PX, height: 12, rx: 2, fill: MTB_TRAIL.legendGround }),
    line(y, paint.casing["line-color"], paint.casing["line-width"]),
    line(y, shape.color, paint.line["line-width"]),
    sign(shape.sign, shape.color, (X1 + X2) / 2, y, strong),
  );
}

type Facility = (typeof FACILITIES)[number];

/** A facility's swatch while the map draws it as one solid line (stressStyle.js FAR_MAX_ZOOM, 2026-12-27), or null: as the map has it, so the key needs no words on it. */
const farSwatch = (facility: Facility, zoom: number | null, className?: string) => {
  const far = zoom !== null && zoom < FAR_MAX_ZOOM ? farLine(facility) : null;
  return far && h("svg", { width: SVG_WIDTH, height: 14, "aria-hidden": "true", className }, line(7, far.color, far.width));
};

/** A facility's swatch: its rails, with the casing of LTS 1's line over them. */
export function FacilitySwatch({ facility, rails, casing, zoom = null }: { facility: Facility; rails: number; casing: number; zoom?: number | null }): ReactElement {
  const far = farSwatch(facility, zoom);
  if (far) return far;
  return h(
    "svg",
    { width: SVG_WIDTH, height: 14, "aria-hidden": "true" },
    h("line", { x1: X1, y1: 7, x2: X2, y2: 7, stroke: facilityColour(facility), strokeWidth: rails, strokeDasharray: dashPx(facility.dash, rails) }),
    // The street between them: on the dark map a road's grey, as the pale rails are lost on white.
    h("line", { x1: X1, y1: 7, x2: X2, y2: 7, stroke: darkMapOn() ? DARK_MAP.topSurface : "#ffffff", strokeWidth: casing }),
  );
}

/** Go's facility swatch, larger than the map so that the painted lane's dots show (our default, unmeasured). */
const GO_FACILITY_SCALE = 1.4;

/** Go's swatch for a bike facility (2026-12-24): its edges on LTS 1's line, as the map draws them. */
function GoFacilitySwatch({ facility, tier, widths, zoom }: { facility: Facility; tier: Tier; widths: ReturnType<typeof legendWidths>; zoom: number | null }): ReactElement {
  const far = farSwatch(facility, zoom, `go-facility-${facility.facility}`);
  if (far) return far;
  const rails = widths.rails[facility.facility];
  const height = Math.ceil(rails * GO_FACILITY_SCALE);
  const at = (stroke: string, width: number, dash?: readonly number[] | null) => line(height / 2, stroke, width * GO_FACILITY_SCALE, dashPx(dash, width * GO_FACILITY_SCALE));
  return h(
    "svg",
    { width: SVG_WIDTH, height, "aria-hidden": "true", className: `go-facility-${facility.facility}` },
    at(facilityColour(facility), rails, facility.dash),
    at(tier.casing, widths.facilityCasing),
    at(tier.color, tier.width),
  );
}

const row = (key: string | number, swatch: ReactElement, short: string, label: string, className?: string) =>
  h(
    "li",
    { key, className },
    swatch,
    h("span", { className: "stress-name" }, short),
    // Avoid is just "Avoid" (OWNER-DECISIONS 441j): said once, not as its name and its label.
    label === short ? null : h("span", { className: "stress-label" }, label),
  );

/** How long a touch holds a key row to show only it (the owner, 2026-12-15), and how far it may drift meanwhile. */
export const HOLD_MS = 500;
const HOLD_SLOP_PX = 10;

/**
 * A key row that is also a toggle (beta feedback, 2026-12-15; stressStyle.js mapLevelFilter): its swatch and name are
 * a button, pressed while the level or facility shows at full strength on the map; a faded one's row is dimmed and its
 * name greyed and set in italics, so the state is not in colour alone (not struck out: the faded roads are still drawn). The long words stay beside the button, out of its name.
 * "Show only this" (the owner, 2026-12-15: "a control click or something to 'only select this'"): Ctrl- or Cmd-click,
 * a touch held HOLD_MS, or Shift+Enter (Ctrl+Enter) calls `onOnly`; the click that ends a hold does not also toggle.
 * While a finger holds it the button is `.holding` (a light fill, decoration only), until the hold fires or is let go.
 */
function ToggleRow({
  swatch,
  short,
  label,
  shown,
  onToggle,
  onOnly,
  describedBy,
  className,
}: {
  swatch: ReactElement;
  short: string;
  label: string;
  shown: boolean;
  onToggle: (shown: boolean) => void;
  onOnly: () => void;
  describedBy: string;
  className?: string;
}): ReactElement {
  const hold = useRef<{ timer: ReturnType<typeof setTimeout>; x: number; y: number } | null>(null);
  // Set once a hold (or a Mac's Ctrl-click, a contextmenu) has shown only this row: the pointer's click after it is
  // swallowed. A keyboard's click (detail 0) never is.
  const done = useRef(false);
  const touch = useRef(false);
  const [holding, setHolding] = useState(false);
  const cancel = () => {
    if (hold.current) clearTimeout(hold.current.timer);
    hold.current = null;
    setHolding(false);
  };
  useEffect(
    () => () => {
      if (hold.current) clearTimeout(hold.current.timer);
    },
    [],
  );
  const only = () => {
    done.current = true;
    onOnly();
  };
  return h(
    "li",
    { className: ["legend-toggle-row", shown ? null : "legend-faded", className].filter(Boolean).join(" ") },
    h(
      "button",
      {
        type: "button",
        className: holding ? "legend-toggle holding" : "legend-toggle",
        "aria-pressed": shown,
        "aria-describedby": describedBy,
        onPointerDown: (event) => {
          done.current = false;
          cancel();
          touch.current = event.pointerType !== "mouse";
          if (!touch.current) return;
          const { clientX: x, clientY: y } = event;
          setHolding(true);
          hold.current = {
            x,
            y,
            timer: setTimeout(() => {
              hold.current = null;
              setHolding(false);
              only();
            }, HOLD_MS),
          };
        },
        onPointerMove: (event) => {
          if (hold.current && Math.hypot(event.clientX - hold.current.x, event.clientY - hold.current.y) > HOLD_SLOP_PX) cancel();
        },
        onPointerUp: cancel,
        onPointerCancel: cancel,
        onPointerLeave: cancel,
        // No menu on a hold; a Mac's Ctrl-click comes as a contextmenu, not a click.
        onContextMenu: (event) => {
          if (event.ctrlKey && !done.current) {
            event.preventDefault();
            only();
          } else if (touch.current) event.preventDefault();
        },
        onClick: (event) => {
          if (done.current) {
            done.current = false;
            if (event.detail !== 0) return;
          }
          if (event.ctrlKey || event.metaKey) onOnly();
          else onToggle(!shown);
        },
        onKeyDown: (event) => {
          if (event.key !== "Enter" || !(event.shiftKey || event.ctrlKey || event.metaKey)) return;
          event.preventDefault();
          onOnly();
        },
      },
      swatch,
      h("span", { className: "stress-name" }, short),
    ),
    label === short ? null : h("span", { className: "stress-label" }, label),
  );
}

/** Go's hint under its key, and the reset that appears once anything is faded. */
export const GO_KEY_HINT = t("Tap to fade or show; hold to show only that one");
export const GO_KEY_SHOW_ALL = t("Show all");
/** The toggles' keyboard way to show only one, in their accessible description. */
export const GO_KEY_KEYS = t("Shift+Enter shows only this one");
/** Plan's hint over its legend. */
export const PLAN_KEY_HINT = tEs("Tap to fade; hold or Ctrl-click to show only one.");
export const PLAN_KEY_KEYS = tEs("Shift+Enter shows only this one.");

/**
 * The id of a key's keyboard words, each of its toggles' accessible description (aria-describedby). The visible
 * tap and hold hint is plain text, read once in its place, not again with every toggle.
 */
const keysId = (id: string) => `${id}-keys`;

/** A key's filter group (stressStyle.js FILTER_KEYS). */
type Group = "levels" | "surfaces" | "facilities" | "mtb";
type Key = number | string;

/**
 * A key's row as its group's toggle; `keys` are what it fades on the map (Go's level: the level and its half step). It
 * shows as on while none of its keys is faded.
 */
function toggle(faded: ReturnType<typeof useMapLevelFilter>, group: Group, keys: Key | Key[], swatch: ReactElement, short: string, label: string, describedBy: string, className?: string) {
  const all = ([] as Key[]).concat(keys);
  return h(ToggleRow, {
    key: `${group}-${all[0]}`,
    swatch,
    short,
    label,
    shown: !all.some((k) => (faded[group] as readonly Key[]).includes(k)),
    onToggle: (on) => setShown(group, keys, on),
    onOnly: () => showOnly(group, keys),
    describedBy,
    className,
  });
}

/**
 * A group's Show all (the owner, 2026-12-16: "a clear reset/show all button, not just a link text"), while a row of
 * it is faded: that group's rows only (`groups`: Go's map key, its road groups). Named for screen readers with its
 * group (`name`, visually hidden), as a key can have several. It moves the focus to the group's first toggle, as it
 * goes itself once pressed.
 */
function ShowAll({ groups, name, label = tEs("Show all") }: { groups: readonly Group[]; name: string; label?: string }): ReactElement | null {
  const state = useMapLevelFilter();
  if (!groups.some((group) => anyFaded(group, state))) return null;
  const reset = (event: MouseEvent<HTMLButtonElement>) => {
    const first = event.currentTarget.closest(".legend-group, .go-map-key, .mtb-trail-legend")?.querySelector<HTMLButtonElement>(".legend-toggle");
    for (const group of groups) showAllIn(group);
    first?.focus();
  };
  return h("button", { type: "button", className: "secondary legend-show-all", onClick: reset }, label, h("span", { className: "visually-hidden" }, ` ${name}`));
}

/** The hint, with its key's Show all (`groups`, named `name`) where it has one. The keyboard's words are for screen readers. */
function LegendFilterBar({ id, hint, keys, groups, name = "", showAll }: { id: string; hint: string; keys: string; groups?: readonly Group[]; name?: string; showAll?: string }): ReactElement {
  return h(
    "p",
    { className: "hint legend-filter" },
    h("span", null, hint),
    h("span", { id: keysId(id), className: "visually-hidden" }, keys),
    groups ? h(ShowAll, { groups, name, label: showAll }) : null,
  );
}

/**
 * A filter group's box (the owner, 2026-12-16: "Put the different selection groups in separate boxes so they are more
 * clear."): an edged box named by its heading, with its rows, its Show all and its own notes (`before`, `after`).
 */
function LegendBox({ id, name, group, before, after, children }: { id: string; name: string; group: Group; before?: ReactElement | null; after?: ReactElement | null; children?: ReactNode }): ReactElement {
  return h("div", { className: `legend-group legend-${group}`, role: "group", "aria-labelledby": id }, h("h4", { id }, name), before, children, after);
}

/** One of Plan's filter groups in its box: its notes, its list of toggles, then its Show all. */
const legendGroup = (id: string, name: string, group: Group, rows: ReactElement[], notes: { before?: ReactElement; after?: ReactElement } = {}) =>
  h(LegendBox, { id: `${id}-${group}`, name, group, before: notes.before, after: notes.after }, [h("ul", { key: "rows", className: "legend" }, ...rows), h(ShowAll, { key: "all", groups: [group], name })]);

/**
 * The mountain-bike trail layer's rows (452a, 456): the unrated trails' brown dashes, then each level, in words.
 * Each is a toggle (the owner, 2026-12-15: "Do this for MTB trails"; stressStyle.js mapLevelFilter `mtb`): tap to
 * fade that difficulty's trails on the map, hold (Ctrl-click, Shift+Enter) to show only them at full strength.
 * Empty once the trails are routable.
 */
function mtbRows(faded: ReturnType<typeof useMapLevelFilter>, describedBy: string): ReactElement[] {
  if (!MTB_LEGEND) return [];
  const strong = accessibilityOn();
  return [
    toggle(faded, "mtb", MTB_UNRATED_KEY, h(MtbTrailSwatch, { strong }), MTB_LEGEND.short, MTB_LEGEND.label, describedBy, "mtb-trail"),
    ...MTB_LEVELS.map((shape) => {
      const words = mtbLevelLegend(shape);
      return toggle(faded, "mtb", shape.level, h(MtbLevelSwatch, { shape, strong }), words.short, words.label, describedBy, `mtb-level mtb-level-${shape.level}`);
    }),
  ];
}

/** The mountain-bike key's box heading. */
export const MTB_KEY_TITLE = tEs("Mountain-bike difficulty");

/**
 * The mountain-bike trails' key, under their switch in Layers' Trails and terrain section, in every ride type
 * (454; the owner, 2026-10-19: "include the legend within the accordion settings in layers"): the trail's row
 * in words, not behind the zoom fold (452a), and a row a level (456), while the layer is on. Null while it is
 * off, or once the trails are routable.
 */
export function MtbTrailLegend(): ReactElement | null {
  useStressStyle();
  const on = useMtbTrails();
  const faded = useMapLevelFilter();
  const id = useId();
  if (!MTB_LEGEND || !on) return null;
  // In Go's Layers too, so its one hint line is Go's own (GO_KEY_HINT).
  return h(
    "div",
    { className: "mtb-trail-legend" },
    h(LegendBox, { id: `${id}-mtb`, name: MTB_KEY_TITLE, group: "mtb" }, [
      h("ul", { key: "rows", className: "legend" }, ...mtbRows(faded, keysId(id)), h("li", { key: "atv" }, h(MtbTrailSwatch, { strong: accessibilityOn(), atv: true }), h("span", { className: "stress-name" }, MTB_ATV_KEY))),
      h(LegendFilterBar, { key: "bar", id, hint: GO_KEY_HINT, keys: GO_KEY_KEYS, groups: ["mtb"], name: MTB_KEY_TITLE, showAll: GO_KEY_SHOW_ALL }),
    ]),
  );
}

/**
 * The panel's stress legend: the tiers, the unpaved mark, what the zoom leaves out,
 * and the bike facilities the map has drawn (`facilities`). Drawn from the tiers in
 * use and legendWidths, so it matches the map at zoom 14 and 15; the map draws the
 * same colors thinner further out, which the hint says, and wider closer in (ZOOMED_OUT_WIDTHS).
 */
export function StressLegend({
  facilities,
  zoom,
  shown,
  foldedZoom = false,
}: {
  facilities: ReadonlySet<string>;
  zoom: number | null;
  shown: boolean;
  /** The zoom explanations behind a disclosure (the Map layers sheet); false keeps them in the text. */
  foldedZoom?: boolean;
}): ReactElement {
  useStressStyle();
  const showHighLanes = useHighStressLanes();
  const faded = useMapLevelFilter();
  const id = useId();
  const describedBy = keysId(id);
  const tiers = currentTiers();
  const widths = legendWidths(tiers);
  const levelRow = (key: number, swatch: ReactElement, short: string, label: string, className?: string) =>
    toggle(faded, "levels", key, swatch, short, label, describedBy, className);
  const lts1 = h(TierSwatch, { tier: tiers[0], widths: widths.tiers[0] });
  return h(
    Fragment,
    null,
    h("p", { className: "hint lts-means" }, LTS_MEANS),
    h(StressPageLink, null),
    h(LegendFilterBar, { id, hint: PLAN_KEY_HINT, keys: PLAN_KEY_KEYS }),
    // Three filters, each with its own Show all (the owner, 2026-12-16; stressStyle.js FILTER_KEYS). Each level, then
    // the half step above it (2026-10-30: half steps in colours of their own), each a toggle of its own.
    legendGroup(
      id,
      tEs("Stress level"),
      "levels",
      tiers.flatMap((tier, i) => [
        levelRow(tier.tier, h(TierSwatch, { tier, widths: widths.tiers[i] }), tier.short, ratingWords(tier.label)),
        ...(tier.tier < 5 ? [levelRow(tier.tier + 0.5, h(HalfStepSwatch, { tier, widths: widths.tiers[i] }), `LTS ${tier.tier + 0.5}`, ratingWords(STEP_WORDS[String(tier.tier + 0.5)]), "half-step-row")] : []),
      ]),
      { after: h("p", { className: "hint" }, HALF_STEP_ZOOM_NOTE) },
    ),
    legendGroup(id, tEs("Surface"), "surfaces", [
      toggle(faded, "surfaces", "paved", lts1, tEs("Paved"), tEs("Paved"), describedBy),
      toggle(faded, "surfaces", "gravel", h(UnpavedSwatch, { tiers, widths: widths.tiers[0], gravel: true }), tEs("Gravel"), GRAVEL_LEGEND, describedBy),
      toggle(faded, "surfaces", "dirt", h(UnpavedSwatch, { tiers, widths: widths.tiers[0] }), tEs("Dirt"), UNPAVED_LEGEND, describedBy),
      toggle(faded, "surfaces", "unknown", h(UnknownSurfaceSwatch, { tier: tiers[0], widths: widths.tiers[0] }), tEs("Surface unknown"), UNKNOWN_SURFACE_LEGEND, describedBy),
      // The mountain-bike trails' rows (452a, 456) are in their own key, under their switch in Trails and terrain
      // (MtbTrailLegend), once in Layers.
    ]),
    // What the tiles leave out as the map zooms out (core/stress_tiles.py).
    h(StressZoomNotes, { zoom, shown, folded: foldedZoom }),
    (facilities.size > 0 || faded.facilities.length > 0) &&
      legendGroup(
        id,
        tEs("Bike infrastructure"),
        "facilities",
        [
          ...FACILITIES.filter((facility) => facilities.has(facility.facility) || faded.facilities.includes(facility.facility)).map((facility) =>
            toggle(faded, "facilities", facility.facility, h(FacilitySwatch, { facility, rails: widths.rails[facility.facility], casing: widths.facilityCasing, zoom }), tEs(facility.short), tEs(facility.label), describedBy),
          ),
          // Sharrows are no facility: said in the row, not a note of its own.
          toggle(faded, "facilities", "none", lts1, tEs("None"), NONE_FACILITY_LEGEND, describedBy),
        ],
        { before: facilityLegendHint(showHighLanes) ? h("p", { className: "hint" }, facilityLegendHint(showHighLanes)) : undefined },
      ),
  );
}

/**
 * Go's short map key, first in its Layers sheet (intuitiveness review, Stephen 2026-11-21: a newcomer read the Metro
 * dots as hazards, and the full key was two taps in and spoke "LTS"): the levels in plain words, each with its half
 * step while the map draws it (`zoom`), Avoid, the edges of paths and bike lanes, and what
 * a station dot is; the codes and surfaces stay in Traffic stress's own key, with How stress ratings work.
 */
export const GO_KEY_TITLE = t("Map key");
export const GO_KEY_WORDS: Readonly<Record<number, string>> = {
  1: t("Calm: comfortable for everyone"),
  2: t("Fine for most adults"),
  3: t("For experienced riders"),
  4: t("Busy, fast traffic"),
  5: t("Best avoided"),
};
/** The edges the map draws beside a line (2026-12-24, the newcomer review): rows to read, not to press, so Layers stays short. */
const GO_KEY_FACILITIES: Readonly<Record<string, string>> = { path: t("Off-road path"), protected: t("Protected bike lane"), lane: t("Painted bike lane") };
export const GO_KEY_SPINES = t("National bike route");
export const GO_KEY_STATION = t("Metro station: its color is the line");

export function GoMapKey({ stations, stationColours, levels = true, zoom = null }: { stations: boolean; stationColours: readonly string[]; levels?: boolean; zoom?: number | null }): ReactElement | null {
  useStressStyle();
  const faded = useMapLevelFilter();
  const id = useId();
  if (!levels && !stations) return null;
  // Below it the map draws only the national routes, so the key has no levels to show or fade.
  const national = zoom !== null && zoom < STRESS_ZOOMS.min;
  const tiers = levels ? currentTiers().filter((tier) => tier.tier in GO_KEY_WORDS) : [];
  const all = currentTiers();
  const widths = legendWidths(all);
  return h(
    "section",
    { className: "go-map-key", "aria-labelledby": "go-map-key-title" },
    h("h3", { id: "go-map-key-title" }, GO_KEY_TITLE),
    // Each level is a toggle (stressStyle.js mapLevelFilter): tap to fade it on the map, half step and all.
    // Hold it (Shift+Enter) to show only it.
    levels && !national
      ? h(
          "ul",
          { className: "legend go-key" },
          ...tiers.map((tier) =>
            toggle(
              faded,
              "levels",
              tier.tier < 5 ? [tier.tier, tier.tier + 0.5] : tier.tier,
              h(tier.tier < 5 && zoom !== null && zoom >= HALF_STEP_MIN_ZOOM ? SplitSwatch : TierSwatch, { tier, widths: widths.tiers[all.indexOf(tier)] }),
              GO_KEY_WORDS[tier.tier],
              GO_KEY_WORDS[tier.tier],
              keysId(id),
            ),
          ),
        )
      : null,
    // Its Show all clears the surface and bike facility fades too: Plan's, shared, and Go has no toggles for them.
    levels && !national ? h(LegendFilterBar, { id, hint: GO_KEY_HINT, keys: GO_KEY_KEYS, groups: ["levels", "surfaces", "facilities"], name: GO_KEY_TITLE, showAll: GO_KEY_SHOW_ALL }) : null,
    // Under the hint, which is of the rows above it: these have nothing to press.
    h(
      "ul",
      { className: "legend go-key" },
      // All the map draws that far out (stressStyle.js spineLayers), so in place of the paths and lanes.
      levels && national
        ? row("spines", h("svg", { width: SVG_WIDTH, height: 14, "aria-hidden": "true" }, line(7, facilityColour(FACILITIES[0]), SPINE_WIDTHS.at(-1)!)), GO_KEY_SPINES, GO_KEY_SPINES)
        : null,
      ...(levels && !national ? FACILITIES : []).map((facility) => {
        const words = GO_KEY_FACILITIES[facility.facility];
        return row(facility.facility, h(GoFacilitySwatch, { facility, tier: all[0], widths, zoom }), words, words);
      }),
      stations
        ? row(
            "station",
            h(
              "svg",
              { width: SVG_WIDTH, height: 14, "aria-hidden": "true" },
              ...stationColours.slice(0, 3).map((colour, i) => h("circle", { key: colour, cx: X1 + 6 + i * 14, cy: 7, r: 5.5, fill: colour, stroke: "#ffffff", strokeWidth: 1.5 })),
            ),
            GO_KEY_STATION,
            GO_KEY_STATION,
          )
        : null,
    ),
    levels ? h(StressPageLink, null) : null,
  );
}

/** The map key's heading and its hint (the owner, 2026-10-19). */
export const MTB_MAP_KEY_TITLE = tEs("Mountain-bike trails");
export const MTB_MAP_KEY_HINT = tEs("Tap a trail for details");
/** The yellow edge's words in both keys (stressStyle.js MTB_ATV_EDGE; the owner, 2026-12-26). */
export const MTB_ATV_KEY = tEs("Shared with ATVs");

/** The key's short names: the level and its colour, as the legend's rows and the road panel say it. */
export function mtbMapKeyRows(): { key: string; name: string }[] {
  return [
    { key: "unrated", name: tEs("Unrated") },
    ...MTB_LEVELS.map((l) => {
      const color = tEs(l.name);
      return { key: String(l.level), name: `${l.level} ${color[0].toUpperCase()}${color.slice(1)}` };
    }),
    { key: "atv", name: MTB_ATV_KEY },
  ];
}

/**
 * The mountain-bike trails' key on the map itself (the owner, 2026-10-19: "Mountain bike trails need to have a
 * key on the map"): while their layer is on and the map is close enough in to draw them (`drawn`), a small box
 * in the map's corner with each look (the unrated brown line, each level, each with its sign, then the ATV trails' yellow edge) and its short name, and that a
 * tap on a trail tells more. Not a control: it has nothing to press. Layers keeps the long words.
 */
export function MtbMapKey({ drawn }: { drawn: boolean }): ReactElement | null {
  useStressStyle();
  const on = useMtbTrails();
  if (!MTB_LEGEND || !on || !drawn) return null;
  const strong = accessibilityOn();
  const rows = mtbMapKeyRows();
  return h(
    "section",
    { className: "mtb-map-key", "aria-label": tEs("Mountain-bike trails key") },
    h("p", { className: "mtb-map-key-title", "aria-hidden": "true" }, MTB_MAP_KEY_TITLE),
    h(
      "ul",
      null,
      ...rows.map((r, i) =>
        h(
          "li",
          { key: r.key },
          i > 0 && MTB_LEVELS[i - 1] ? h(MtbLevelSwatch, { shape: MTB_LEVELS[i - 1], strong }) : h(MtbTrailSwatch, { strong, atv: r.key === "atv" }),
          h("span", null, r.name),
        ),
      ),
    ),
    h("p", { className: "mtb-map-key-hint" }, MTB_MAP_KEY_HINT),
  );
}
