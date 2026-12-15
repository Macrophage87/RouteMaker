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
import { createElement as h, Fragment, useEffect, useId, useRef, type MouseEvent, type ReactElement } from "react";
import { t } from "./i18n.ts";
import { STRESS_ZOOMS } from "./mapStyle.ts";
import { METRES_PER_MILE, formatDistance } from "./format.ts";
import {
  ALLEY_MIN_ZOOM,
  BESIDE_ROAD_MIN_ZOOM,
  FACILITIES,
  LEGEND_SWATCH_PX,
  MTB_TRAILS_ROUTABLE,
  MTB_TRAIL,
  MTB_HALO,
  MTB_LEVELS,
  MTB_MIN_ZOOM,
  HALF_STEP_MIN_ZOOM,
  SOLID_MIN_ZOOM,
  CITY_LADDER,
  UNKNOWN_SURFACE_DASH,
  UNPAVED_DASH,
  accessibilityOn,
  anyMtbHidden,
  anyStressHidden,
  currentTiers,
  halfStep,
  mtbTrailPaint,
  mtbTrailHaloPaint,
  mtbTicksPaint,
  MTB_TICKS,
  mtbLevelPaint,
  legendWidths,
  MTB_UNRATED_KEY,
  setFacilityShown,
  setLevelShown,
  setMtbLevelShown,
  showAllMtbOnMap,
  showAllStressOnMap,
  showOnlyFacility,
  showOnlyLevel,
  showOnlyMtbLevel,
  unpavedWidth,
} from "../stressStyle.js";
import { useHighStressLanes, useMapLevelFilter, useMtbTrails, useStressStyle } from "../useStressStyle.ts";
import { HIGH_STRESS_LANES_LABEL } from "./highStressLanesSwitch.ts";
import { isPlainClick, rememberPlanForPage, tabSession } from "./signIn.ts";
import { STEP_WORDS } from "./stepWords.ts";

/**
 * The one phrase for what the map shows zoomed out, wherever the legend says
 * it (review of round 1: it had three names for one thing). Since
 * OWNER-DECISIONS 375, 377 and 378 that is the long-distance ones only: the
 * paths on regional or national bike routes, the long named trails, and the
 * roads closed to cars at set times. It says which, because a rider who cannot
 * see the map cannot tell a trail left out from a trail that is not there
 * (accessibility review SF3, spec review SF2 of ZOOMED-TRAILS).
 */
export const ZOOMED_OUT =
  "Zoomed out, only the long-distance paths and trails are shown: those on regional or national bike routes, " +
  "long named trails, and roads closed to cars at set times.";

/**
 * The run a named paved trail needs to show at z11 and at z10, in miles
 * (`pipeline.schema.Z11_PAVED_RUN_MI` and `Z10_PAVED_RUN_MI`, OWNER-DECISIONS 375
 * and 380; tests/test_stress_tiles.py holds them equal).
 */
export const PAVED_RUN_MI = { 11: 2.5, 10: 5 };

/**
 * OWNER-DECISIONS 452a: the mountain-bike trails draw in a look of their own that says they are not
 * used for routes (stressStyle.js, MTB_TRAIL), and the legend says so in words in a row of its own,
 * so a rider who cannot see the map knows what the brown dashed line on a ticked white edge is. The row's name and words;
 * null once they are routable (a future mountain-bike mode, MTB_TRAILS_ROUTABLE). Gravel, Mountain Goat and
 * Mountain Bike route on them, the rated ones too since the owner's choice of 2026-10-19 ("Rated, MTB and Gravel").
 */
export const MTB_LEGEND: { short: string; label: string } | null = MTB_TRAILS_ROUTABLE
  ? null
  : { short: "Mountain-bike trail", label: "Only off-road ride types route on these (Gravel, Mountain Goat and Mountain Bike): brown dashes on a white edge with dark ticks for an unrated trail. Rated ones show by level below; Gravel and Mountain Goat also ride green (level 1) trails." };

type MtbLevel = (typeof MTB_LEVELS)[number];

/**
 * OWNER-DECISIONS 456: a rated mountain-bike trail's row, one a level, naming the level in words (its number
 * and colour), what it is on the two scales, and its pattern, so the colour is never the only cue. The row's
 * name is the road panel's wording (core/segment_info.py, mtb_level_words): "Level 2 (blue)".
 */
export function mtbLevelLegend(shape: MtbLevel): { short: string; label: string } {
  const who = shape.level <= OFFROAD_MAX_LEVEL ? "Only Gravel, Mountain Goat and Mountain Bike route on it." : "Only Mountain Bike routes use it.";
  return {
    short: `Level ${shape.level} (${shape.name})`,
    label: `Mountain-bike trail rated ${shape.scale}: ${shape.name} ${shape.pattern} on a white edge with dark ticks. ${who}`,
  };
}

/** The hardest level Gravel and Mountain Goat ride (routemaker/singletrack.py OFFROAD_MAX_LEVEL; the owner, 2026-10-19). */
export const OFFROAD_MAX_LEVEL = 1;

/** Where the paths and trails the long-distance rule leaves out come back (STRESS_ZOOMS.quiet). */
export function everyTrailFrom(quiet: number): string {
  return `Every other path and trail, the short ones too, shows from zoom ${quiet}. Mountain-bike trails show from zoom ${MTB_MIN_ZOOM} when their layer is on, and at every zoom in Mountain Bike.`;
}

/** A planned route is drawn whole at every zoom (OWNER-DECISIONS 391). */
export const ROUTE_AT_EVERY_ZOOM =
  "A route you plan still shows its own busy stretches and junction warnings at every zoom.";

/** The bike-facility legend's note on the protected lanes the zoomed-out map leaves out. */
export const ROADWAY_LANES = "Protected lanes in the roadway show with their street.";

/**
 * Roads closed to cars (the owner, 2026-09-29: "One note: Car-free roads
 * should be regarded the same as an off-road path on a map."), and those
 * closed at set times, which follow the ride time chosen ("Path on weekends
 * only").
 */
export const CAR_FREE_NOTE =
  "Roads closed to cars are shown as traffic-free paths, and roads closed only at set times, such as Sligo Creek " +
  "Parkway on weekends, are too when that ride time is chosen.";

/** The notice for the zoom the map is at, when the overlay is shown; null when there is none. */
export function stressZoomNotice(zoom: number | null, shown: boolean): string | null {
  if (zoom === null || !shown) return null;
  if (zoom < STRESS_ZOOMS.min) return "Zoom in to see traffic-free paths, trails and traffic stress.";
  if (zoom < STRESS_ZOOMS.quiet) return `Zoom in to see more paths and trails and traffic stress on every road. ${ZOOMED_OUT}`;
  return null;
}

/**
 * Sidewalks are left to the route (the owner, 2026-11-30: "Sidewalks should generally only be shown when routed on";
 * stressStyle.js hiddenSidewalk).
 */
export const SIDEWALKS_NOTE = "Most sidewalks show only on a route that rides them, or where one is the only link between trails.";

/** The standing note on what is drawn at which zoom. */
export function stressZoomHint(zoom: number | null): string {
  const { min, quiet } = STRESS_ZOOMS;
  let text =
    `${ZOOMED_OUT} A named paved trail counts when it runs ${formatDistance(PAVED_RUN_MI[11] * METRES_PER_MILE)} ` +
    `or more at zoom 11, or ${formatDistance(PAVED_RUN_MI[10] * METRES_PER_MILE)} at zoom 10 and further out; an unpaved one ` +
    `needs a regional bike route or a longer run. Trails beside a road count ` +
    `the same way. Lines are drawn thinner at zoom 11 and further out. ${ROUTE_AT_EVERY_ZOOM} ` +
    `${everyTrailFrom(quiet)} From zoom ${quiet} the busy roads at LTS 3 and above and the quiet streets and footways ` +
    `show too, the busy roads faintly until zoom ${SOLID_MIN_ZOOM}. In a dense city grid the main bike routes come first: ` +
    `paths, protected lanes, popular corridors and long calm streets from zoom ${CITY_LADDER.major}, painted lanes from zoom ` +
    `${CITY_LADDER.lane}, and every other street and path from zoom ${CITY_LADDER.street}. The calm streets and crossings that join the bike routes and trails show from zoom ${CITY_LADDER.major}; bits that join nothing, and dead-end streets, wait for zoom ${CITY_LADDER.street}. Roads bikes may not use, such as expressways, are left unmarked. ${SIDEWALKS_NOTE} A busy road with a bike lane ` +
    `or path mapped beside it shows only from zoom ${BESIDE_ROAD_MIN_ZOOM}, and faintly, so the bike lane is the ` +
    `main line. Alleys show only from zoom ${ALLEY_MIN_ZOOM}, faintly, and the roads inside cemeteries, parking ` +
    `lots, military bases, airports, secure government sites, such as prisons and guarded research campuses, and gated communities, not at ` +
    `all, but for the numbered public roads and the few streets open to the public through them. Further out than zoom ${min} nothing is drawn, and streets with no ` +
    `stress rating are not drawn.`;
  if (zoom !== null) text += ` The map is at zoom ${Math.floor(zoom)}.`;
  return text;
}

/** The link text of the disclosure the sidebar's Map layers sheet puts the zoom explanations behind (OWNER-DECISIONS 312). */
export const ZOOM_LEVELS_LINK = "What each zoom level shows";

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
  const hint = h("p", { className: "hint" }, stressZoomHint(zoom));
  const carFree = h("p", { className: "hint" }, CAR_FREE_NOTE);
  if (folded) {
    return h(
      Fragment,
      null,
      noticeEl,
      h("details", { className: "fold zoom-notes" }, h("summary", null, ZOOM_LEVELS_LINK), h("div", { className: "fold-body" }, hint, carFree)),
    );
  }
  return h(Fragment, null, noticeEl, hint, carFree);
}

// ---- The legend itself (moved out of App.tsx so a test renders it) ----------

/** The legend's first line: what "LTS" is, said once in plain words (the a11y review's N2), to 4.5 as its rows go (2026-10-30). Not translated, as the rows are not. */
export const LTS_MEANS = "LTS is Level of Traffic Stress, in half steps from 1 (calmest) to 4.5 (heaviest traffic); Avoid is legal but best avoided.";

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
export const STRESS_PAGE_TEXT = "How stress ratings work";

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

/** The unpaved mark's line in the legend: what it is, and that an unpaved trail has no edge lines. */
export const UNPAVED_LEGEND =
  "Brown, darker = busier: dirt, grass or another natural surface, or a rutted unpaved track, with the dashes above and a dotted center line. An unpaved trail has no edge lines, which a paved path has. A short bridge is drawn like the trail it is on; tap it to read its own surface.";

/** The gravel row (the owner, 2026-10-21: "Maybe make natural surface trails brown and gravel grey?"; stressStyle.js GRAVEL_PALETTES). */
export const GRAVEL_LEGEND =
  "Grey, darker = busier: gravel, or an unpaved surface with nothing rougher mapped, with the same dashes and dotted center line as dirt.";

/**
 * The surface-unknown line's entry (OWNER-DECISIONS 376, A): the shape that says so, in words, and why.
 * A paved path has edge lines; an unpaved trail is brown with a dotted center line; this is neither.
 */
export const UNKNOWN_SURFACE_LEGEND =
  "A park path or trail away from roads with no surface mapped in OpenStreetMap, so it may be paved or unpaved: short dashes in the LTS 1 colors, with no edge lines. A trail beside a road, or a path built for bicycles (a bike path or a path signed for bicycles), with no surface mapped shows as a paved path.";

/** The bike-facility legend's words, with the lane switch's state. */
export function facilityLegendHint(showHighLanes: boolean): string {
  return (
    "Bike facilities are edges on either side of the stress line: a solid dark rail for a paved path, blocks like posts for a " +
    "protected lane, and a thin dotted rail for paint. An unpaved trail has no edge lines, only the dotted center line. " +
    "Painted lanes on heavy-traffic (LTS 4) and best-avoided roads are " +
    (showHighLanes ? "shown, because the switch above is on." : `hidden unless you turn on "${HIGH_STRESS_LANES_LABEL}".`)
  );
}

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

/** A tier's swatch: its casing, its gap colour where it is dashed (OWNER-DECISIONS 356), then its line with its dash, at the map's widths. */
export function TierSwatch({ tier, widths }: { tier: Tier; widths: { line: number; casing: number; ring?: number } }): ReactElement {
  // The ring outside the casing (371): the map's near-black one, or the legend's own (Avoid's grey).
  const ring = tier.ring ?? tier.legendRing;
  return h(
    "svg",
    { width: SVG_WIDTH, height: 12, "aria-hidden": "true" },
    ring ? line(6, ring, widths.ring ?? widths.casing + 2) : null,
    line(6, tier.casing, widths.casing),
    tier.dash ? line(6, tier.gap ?? tier.casing, widths.line) : null,
    line(6, tier.color, widths.line, dashPx(tier.dash, widths.line)),
  );
}

/**
 * The half step above `tier`'s swatch (2026-10-30), as the map draws one from HALF_STEP_MIN_ZOOM: its own ring,
 * edge and line over its level's pattern, or in the colour-blind-friendly palette its level's swatch with the
 * next level's dash (and its outline, where it has one) over it.
 */
export function HalfStepSwatch({ tier, widths }: { tier: Tier; widths: { line: number; casing: number; ring?: number } }): ReactElement {
  const half = halfStep(tier.tier, currentTiers())!;
  if (half.solid) {
    return h(
      "svg",
      { width: SVG_WIDTH, height: 12, "aria-hidden": "true", className: "half-step" },
      half.ring ? line(6, half.ring, widths.casing + 2) : null,
      line(6, half.outline, widths.casing),
      line(6, half.color, widths.line, dashPx(tier.dash, widths.line)),
    );
  }
  return h(
    "svg",
    { width: SVG_WIDTH, height: 12, "aria-hidden": "true", className: "half-step" },
    tier.ring ? line(6, tier.ring, widths.ring ?? widths.casing + 2) : null,
    line(6, tier.casing, widths.casing),
    tier.dash ? line(6, tier.gap ?? tier.casing, widths.line) : null,
    line(6, tier.color, widths.line, dashPx(tier.dash, widths.line)),
    half.outline ? line(6, half.outline, widths.line + 2, dashPx(half.dash, widths.line)) : null,
    line(6, half.color, widths.line, dashPx(half.dash, widths.line)),
  );
}

/** What a half step's row says besides its words: the map shows it from street level only (below, as its level). */
export const HALF_STEP_ZOOM_NOTE = `Half steps show from zoom ${HALF_STEP_MIN_ZOOM}; zoomed out they look like the level below.`;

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

/** The shared not-for-routes ticks (452a), as the map draws them, for a swatch (14 px high, centred at 7). */
function ticks(strong: boolean): ReactElement {
  const paint = mtbTicksPaint(strong);
  return line(7, paint["line-color"], paint["line-width"], dashPx(MTB_TICKS.dash, paint["line-width"]));
}

/**
 * The mountain-bike trail's swatch (452a): its dark ticks, white edge and brown dashes at the map's widths, on a strip of the
 * base map's earth colour, as the map draws them, so they read in a dark panel too.
 */
export function MtbTrailSwatch({ strong }: { strong: boolean }): ReactElement {
  const paint = mtbTrailPaint(strong);
  const width = paint["line-width"];
  return h(
    "svg",
    { width: SVG_WIDTH, height: 14, "aria-hidden": "true", className: "mtb-trail-swatch" },
    h("rect", { x: X1, y: 1, width: LEGEND_SWATCH_PX, height: 12, rx: 2, fill: MTB_TRAIL.legendGround }),
    ticks(strong),
    line(7, MTB_HALO.color, mtbTrailHaloPaint(strong)["line-width"]),
    line(7, paint["line-color"], width, dashPx(MTB_TRAIL.dash, width)),
  );
}

/**
 * A mountain-bike level's swatch (456): the dark ticks, its white edge and its coloured pattern at the map's widths, on a strip of
 * the base map's earth colour, as the map draws them.
 */
export function MtbLevelSwatch({ shape, strong }: { shape: MtbLevel; strong: boolean }): ReactElement {
  const paint = mtbLevelPaint(shape.level, strong);
  const width = paint.line["line-width"];
  return h(
    "svg",
    { width: SVG_WIDTH, height: 14, "aria-hidden": "true", className: `mtb-level-swatch mtb-level-swatch-${shape.level}` },
    h("rect", { x: X1, y: 1, width: LEGEND_SWATCH_PX, height: 12, rx: 2, fill: MTB_TRAIL.legendGround }),
    ticks(strong),
    line(7, paint.casing["line-color"], paint.casing["line-width"]),
    line(7, shape.color, width, dashPx(shape.dash, width)),
  );
}

type Facility = (typeof FACILITIES)[number];

/** A facility's swatch: its rails, with the casing of LTS 1's line over them. */
export function FacilitySwatch({ facility, rails, casing }: { facility: Facility; rails: number; casing: number }): ReactElement {
  return h(
    "svg",
    { width: SVG_WIDTH, height: 14, "aria-hidden": "true" },
    h("line", { x1: X1, y1: 7, x2: X2, y2: 7, stroke: facility.color, strokeWidth: rails, strokeDasharray: dashPx(facility.dash, rails) }),
    h("line", { x1: X1, y1: 7, x2: X2, y2: 7, stroke: "#ffffff", strokeWidth: casing }),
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
 * a button, pressed while the level or facility shows on the map; a hidden one's row is dimmed and its name struck
 * through, so the state is not in colour alone. The long words stay beside the button, out of its name.
 * "Show only this" (the owner, 2026-12-15: "a control click or something to 'only select this'"): Ctrl- or Cmd-click,
 * a touch held HOLD_MS, or Shift+Enter (Ctrl+Enter) calls `onOnly`; the click that ends a hold does not also toggle.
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
  const cancel = () => {
    if (hold.current) clearTimeout(hold.current.timer);
    hold.current = null;
  };
  useEffect(() => cancel, []);
  const only = () => {
    done.current = true;
    onOnly();
  };
  return h(
    "li",
    { className: ["legend-toggle-row", shown ? null : "legend-hidden", className].filter(Boolean).join(" ") },
    h(
      "button",
      {
        type: "button",
        className: "legend-toggle",
        "aria-pressed": shown,
        "aria-describedby": describedBy,
        onPointerDown: (event) => {
          done.current = false;
          cancel();
          touch.current = event.pointerType !== "mouse";
          if (!touch.current) return;
          const { clientX: x, clientY: y } = event;
          hold.current = {
            x,
            y,
            timer: setTimeout(() => {
              hold.current = null;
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

/** Go's hint under its key, and the reset that appears once anything is hidden. */
export const GO_KEY_HINT = t("Tap to hide or show; hold to show only that one");
export const GO_KEY_SHOW_ALL = t("Show all");
/** The toggles' keyboard way to show only one, in their accessible description. */
export const GO_KEY_KEYS = t("Shift+Enter shows only this one");
/** Plan's hint over its legend (Plan is in English). */
export const PLAN_KEY_HINT = "Tap a level or bike facility to hide or show it on the map; hold it or Ctrl-click it to show only that one.";
export const PLAN_KEY_KEYS = "Shift+Enter shows only this one.";

/** The ids of a key's hint and its keyboard words, which describe each of its toggles. */
const hintIds = (id: string) => ({ hint: `${id}-hint`, keys: `${id}-keys`, both: `${id}-hint ${id}-keys` });

/**
 * The hint, and "Show all" while anything of its key is hidden (`mtb`: the mountain-bike difficulties, else the stress
 * levels and bike facilities; each key's Show all brings back its own rows only). Show all moves the focus to the
 * first toggle beside it (the key's first row), as it goes itself once pressed. The keyboard's words are for screen
 * readers (aria-describedby).
 */
function LegendFilterBar({
  id,
  hint,
  keys,
  showAll,
  mtb = false,
  className = "hint legend-filter",
}: {
  id: string;
  hint: string;
  keys: string;
  showAll: string;
  mtb?: boolean;
  className?: string;
}): ReactElement {
  const state = useMapLevelFilter();
  const hidden = mtb ? anyMtbHidden(state) : anyStressHidden(state);
  const reset = (event: MouseEvent<HTMLButtonElement>) => {
    const first = event.currentTarget.closest(".legend-filter")?.parentElement?.querySelector<HTMLButtonElement>(".legend-toggle");
    if (mtb) showAllMtbOnMap();
    else showAllStressOnMap();
    first?.focus();
  };
  return h(
    "p",
    { className },
    h("span", { id: hintIds(id).hint }, hint),
    h("span", { id: hintIds(id).keys, className: "visually-hidden" }, keys),
    hidden ? h("button", { type: "button", className: "link legend-show-all", onClick: reset }, showAll) : null,
  );
}

/**
 * The mountain-bike trail layer's rows (452a, 456): the unrated trails' brown dashes, then each level, in words.
 * Each is a toggle (the owner, 2026-12-15: "Do this for MTB trails"; stressStyle.js mapLevelFilter `mtb`): tap to
 * hide that difficulty's trails on the map, hold (Ctrl-click, Shift+Enter) to show only them.
 * Empty once the trails are routable.
 */
function mtbRows(hidden: readonly number[], describedBy: string): ReactElement[] {
  if (!MTB_LEGEND) return [];
  const strong = accessibilityOn();
  const toggle = (level: number, swatch: ReactElement, short: string, label: string, className: string) =>
    h(ToggleRow, {
      key: `mtb-${level}`,
      swatch,
      short,
      label,
      shown: !hidden.includes(level),
      onToggle: (on) => setMtbLevelShown(level, on),
      onOnly: () => showOnlyMtbLevel(level),
      describedBy,
      className,
    });
  return [
    toggle(MTB_UNRATED_KEY, h(MtbTrailSwatch, { strong }), MTB_LEGEND.short, MTB_LEGEND.label, "mtb-trail"),
    ...MTB_LEVELS.map((shape) => {
      const words = mtbLevelLegend(shape);
      return toggle(shape.level, h(MtbLevelSwatch, { shape, strong }), words.short, words.label, `mtb-level mtb-level-${shape.level}`);
    }),
  ];
}

/**
 * The mountain-bike trails' key, under their switch in Layers' Trails and terrain section, in every ride type
 * (454; the owner, 2026-10-19: "include the legend within the accordion settings in layers"): the trail's row
 * in words, not behind the zoom fold (452a), and a row a level (456), while the layer is on. Null while it is
 * off, or once the trails are routable.
 */
export function MtbTrailLegend(): ReactElement | null {
  useStressStyle();
  const on = useMtbTrails();
  const hidden = useMapLevelFilter();
  const id = useId();
  if (!MTB_LEGEND || !on) return null;
  // In Go's Layers too, so its one hint line is Go's own, translated (GO_KEY_HINT); Plan shows it in English.
  return h(
    "div",
    { className: "mtb-trail-legend" },
    h("ul", { className: "legend", "aria-label": "Mountain-bike trail legend" }, ...mtbRows(hidden.mtb, hintIds(id).both)),
    h(LegendFilterBar, { id, hint: GO_KEY_HINT, keys: GO_KEY_KEYS, showAll: GO_KEY_SHOW_ALL, mtb: true }),
  );
}

/**
 * The panel's stress legend: the tiers, the unpaved mark, what the zoom leaves out,
 * and the bike facilities the map has drawn (`facilities`). Drawn from the tiers in
 * use and legendWidths, so it cannot differ from the map from zoom 12; below it the
 * map draws the same colours thinner (ZOOMED_OUT_SCALE), which the hint says.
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
  const hidden = useMapLevelFilter();
  const id = useId();
  const describedBy = hintIds(id).both;
  const tiers = currentTiers();
  const widths = legendWidths(tiers);
  return h(
    Fragment,
    null,
    h("p", { className: "hint lts-means" }, LTS_MEANS),
    h(StressPageLink, null),
    h(LegendFilterBar, { id, hint: PLAN_KEY_HINT, keys: PLAN_KEY_KEYS, showAll: "Show all" }),
    h(
      "ul",
      { className: "legend", "aria-label": "Traffic stress legend" },
      // Each level, then the half step above it (2026-10-30: half steps in colours of their own). A level's row is
      // its toggle; its half step's follows it, hidden with it (stressStyle.js mapLevelFilter).
      ...tiers.flatMap((tier, i) => {
        const shown = !hidden.levels.includes(tier.tier);
        return [
          h(ToggleRow, {
            key: tier.tier,
            swatch: h(TierSwatch, { tier, widths: widths.tiers[i] }),
            short: tier.short,
            label: tier.label,
            shown,
            onToggle: (on) => setLevelShown(tier.tier, on),
            onOnly: () => showOnlyLevel(tier.tier),
            describedBy,
          }),
          ...(tier.tier < 5 ? [row(`${tier.tier}h`, h(HalfStepSwatch, { tier, widths: widths.tiers[i] }), `LTS ${tier.tier + 0.5}`, STEP_WORDS[String(tier.tier + 0.5)], shown ? "half-step-row" : "half-step-row legend-hidden")] : []),
        ];
      }),
      row("gravel", h(UnpavedSwatch, { tiers, widths: widths.tiers[0], gravel: true }), "Gravel", GRAVEL_LEGEND),
      row("unpaved", h(UnpavedSwatch, { tiers, widths: widths.tiers[0] }), "Dirt", UNPAVED_LEGEND),
      row("unknown", h(UnknownSurfaceSwatch, { tier: tiers[0], widths: widths.tiers[0] }), "Surface unknown", UNKNOWN_SURFACE_LEGEND),
      // The mountain-bike trails' rows (452a, 456) are in their own key, under their switch in Trails and terrain
      // (MtbTrailLegend), once in Layers.
    ),
    h("p", { className: "hint" }, HALF_STEP_ZOOM_NOTE),
    // What the tiles leave out as the map zooms out (core/stress_tiles.py).
    h(StressZoomNotes, { zoom, shown, folded: foldedZoom }),
    (facilities.size > 0 || hidden.facilities.length > 0) &&
      h(
        Fragment,
        null,
        h("p", { className: "hint" }, facilityLegendHint(showHighLanes)),
        h(
          "ul",
          { className: "legend", "aria-label": "Bike facility legend" },
          ...FACILITIES.filter((facility) => facilities.has(facility.facility) || hidden.facilities.includes(facility.facility)).map((facility) =>
            h(ToggleRow, {
              key: facility.facility,
              swatch: h(FacilitySwatch, { facility, rails: widths.rails[facility.facility], casing: widths.facilityCasing }),
              short: facility.short,
              label: facility.label,
              shown: !hidden.facilities.includes(facility.facility),
              onToggle: (on) => setFacilityShown(facility.facility, on),
              onOnly: () => showOnlyFacility(facility.facility),
              describedBy,
            }),
          ),
        ),
        h("p", { className: "hint" }, `Sharrows count as ordinary streets. ${ROADWAY_LANES}`),
      ),
  );
}

/**
 * Go's short map key, first in its Layers sheet (intuitiveness review, Stephen 2026-11-21: a newcomer read the Metro
 * dots as hazards, and the full key was two taps in and spoke "LTS"): the whole levels in plain words, Avoid, and what
 * a station dot is; the codes, half steps and surfaces stay in Traffic stress's own key, with How stress ratings work.
 */
export const GO_KEY_TITLE = t("Map key");
export const GO_KEY_WORDS: Readonly<Record<number, string>> = {
  1: t("Calm: comfortable for everyone"),
  2: t("Fine for most adults"),
  3: t("For experienced riders"),
  4: t("Busy, fast traffic"),
  5: t("Best avoided"),
};
export const GO_KEY_STATION = t("Metro station: its colour is the line");

export function GoMapKey({ stations, stationColours, levels = true }: { stations: boolean; stationColours: readonly string[]; levels?: boolean }): ReactElement | null {
  useStressStyle();
  const hidden = useMapLevelFilter();
  const id = useId();
  if (!levels && !stations) return null;
  const tiers = levels ? currentTiers().filter((tier) => tier.tier in GO_KEY_WORDS) : [];
  const widths = legendWidths(currentTiers());
  const all = currentTiers();
  return h(
    "section",
    { className: "go-map-key", "aria-labelledby": "go-map-key-title" },
    h("h3", { id: "go-map-key-title" }, GO_KEY_TITLE),
    h(
      "ul",
      { className: "legend go-key" },
      // Each level is a toggle (stressStyle.js mapLevelFilter): tap to hide it on the map, half step and all.
      // Hold it (Shift+Enter) to show only it.
      ...tiers.map((tier) =>
        h(ToggleRow, {
          key: tier.tier,
          swatch: h(TierSwatch, { tier, widths: widths.tiers[all.indexOf(tier)] }),
          short: GO_KEY_WORDS[tier.tier],
          label: GO_KEY_WORDS[tier.tier],
          shown: !hidden.levels.includes(tier.tier),
          onToggle: (on) => setLevelShown(tier.tier, on),
          onOnly: () => showOnlyLevel(tier.tier),
          describedBy: hintIds(id).both,
        }),
      ),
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
    levels ? h(LegendFilterBar, { id, hint: GO_KEY_HINT, keys: GO_KEY_KEYS, showAll: GO_KEY_SHOW_ALL }) : null,
    levels ? h(StressPageLink, null) : null,
  );
}

/**
 * The map key's heading and its one hint line (the owner, 2026-10-19; its rows toggles since 2026-12-15). Plan's
 * alone, so in English, as Plan's legend hint (PLAN_KEY_HINT).
 */
export const MTB_MAP_KEY_TITLE = "Mountain-bike trails";
export const MTB_MAP_KEY_HINT = "Tap a level to hide or show it; hold or Ctrl-click to show only that one. Tap a trail for details.";

/** The key's short names: the level and its color, as the legend's rows and the road panel say it; `level` is its filter's (mapLevelFilter `mtb`). */
export function mtbMapKeyRows(): { key: string; name: string; level: number }[] {
  return [
    { key: "unrated", name: "Unrated", level: MTB_UNRATED_KEY },
    ...MTB_LEVELS.map((l) => ({ key: String(l.level), name: `${l.level} ${l.name[0].toUpperCase()}${l.name.slice(1)}`, level: l.level })),
  ];
}

/**
 * The mountain-bike trails' key on the map itself (the owner, 2026-10-19: "Mountain bike trails need to have a
 * key on the map"): while their layer is on and the map is close enough in to draw them (`drawn`), a small box
 * in the map's corner with each look (the unrated brown dashes, then each level) and its short name, and that a
 * tap on a trail tells more. Each row is a toggle (the owner, 2026-12-15: "Do this for MTB trails. For instance, some
 * people might want to filter out the trails they wouldn't ride on as too difficult"; stressStyle.js mapLevelFilter
 * `mtb`), shared with Layers' legend: tap to hide that difficulty's trails, hold or Ctrl-click to show only them,
 * Show all while any is hidden. Layers keeps the long words.
 */
export function MtbMapKey({ drawn }: { drawn: boolean }): ReactElement | null {
  useStressStyle();
  const on = useMtbTrails();
  const hidden = useMapLevelFilter();
  const id = useId();
  if (!MTB_LEGEND || !on || !drawn) return null;
  const strong = accessibilityOn();
  const rows = mtbMapKeyRows();
  return h(
    "section",
    { className: "mtb-map-key", "aria-label": MTB_MAP_KEY_TITLE + " key" },
    h("p", { className: "mtb-map-key-title", "aria-hidden": "true" }, MTB_MAP_KEY_TITLE),
    h(
      "ul",
      null,
      ...rows.map((r, i) =>
        h(ToggleRow, {
          key: r.key,
          swatch: i === 0 ? h(MtbTrailSwatch, { strong }) : h(MtbLevelSwatch, { shape: MTB_LEVELS[i - 1], strong }),
          short: r.name,
          label: r.name,
          shown: !hidden.mtb.includes(r.level),
          onToggle: (shown) => setMtbLevelShown(r.level, shown),
          onOnly: () => showOnlyMtbLevel(r.level),
          describedBy: hintIds(id).both,
        }),
      ),
    ),
    h(LegendFilterBar, { id, hint: MTB_MAP_KEY_HINT, keys: PLAN_KEY_KEYS, showAll: "Show all", mtb: true, className: "mtb-map-key-hint legend-filter" }),
  );
}
