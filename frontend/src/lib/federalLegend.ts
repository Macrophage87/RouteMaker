/**
 * The panel's Federal land section, shown only for a Mass Ride: the switch, the
 * status of the data, the points on it and the standing note; the legend and the
 * help are in its Layers section. Written with
 * createElement so a test renders it (as pointsList.ts, stressLegend.ts).
 *
 * The legend draws each kind with the map's own pattern and outline dash and
 * names the pattern in words, so no kind is told apart by colour alone.
 */
import { Bullets } from "./bullets.ts";
import { createElement as h, type ReactElement } from "react";
import { t, tEs } from "./i18n.ts";
import {
  FEDERAL_KINDS,
  FEDERAL_NOTE,
  FEDERAL_STYLE,
  PATTERN_SIZE,
  federalPatternPath,
  federalShown,
  type FederalKind,
  type FederalPoint,
} from "./federalLand.ts";
import type { PresetId } from "./presets.ts";
import { LayerSection } from "./layerSection.ts";

export type FederalStatus = "loading" | "ready" | "unavailable";

export const FEDERAL_HEADING = tEs("Federal land");
/**
 * The help, in two short paragraphs, the ownership caveat on its own (the a11y
 * review's SF6). No promise of callouts to come, and no "above": the legend is
 * hidden while the switch is off.
 */
export const FEDERAL_HELP = tEs(
  "Tap an area, or press I on the map, for its name and manager. The list under the switch names the areas your points are on.",
);
export const FEDERAL_OWNERSHIP = tEs(
  "Shaded: owned or kept by the federal government. That is not police jurisdiction: most roads there are still city roads. It matters most for stopping, and for the parkways.",
);
/**
 * What the route's own warnings look like (item 239; lib/federalStops.ts): the badge on a marker
 * and in the points list, and the Directions' lines.
 */
export const FEDERAL_BADGE = tEs("! marks your points on federal land. Directions names them, and any National Park Service parkway you ride.");
export const FEDERAL_UNAVAILABLE = tEs("Federal land shading is unavailable for now. The map and your route are not affected.");
export const FEDERAL_LOADING = tEs("Loading federal land…");

export function FederalSwatch({ kind }: { kind: FederalKind }): ReactElement {
  const style = FEDERAL_STYLE[kind];
  const id = `federal-swatch-${kind}`;
  const size = PATTERN_SIZE;
  return h(
    "svg",
    { width: 24, height: 16, "aria-hidden": "true", className: "federal-swatch" },
    h(
      "defs",
      null,
      h(
        "pattern",
        { id, width: size, height: size, patternUnits: "userSpaceOnUse" },
        h("path", { d: federalPatternPath(kind), fill: style.colour }),
      ),
    ),
    h("rect", { x: 1, y: 1, width: 22, height: 14, fill: style.colour, fillOpacity: 0.1 }),
    h("rect", { x: 1, y: 1, width: 22, height: 14, fill: `url(#${id})`, fillOpacity: 0.45 }),
    h("rect", {
      x: 1,
      y: 1,
      width: 22,
      height: 14,
      fill: "none",
      stroke: style.colour,
      strokeWidth: 1.25,
      strokeDasharray: style.dash.length ? style.dash.map((d) => d * 1.25).join(" ") : undefined,
    }),
  );
}

export function FederalLegend(): ReactElement {
  return h(
    "ul",
    { className: "legend federal-legend", "aria-label": tEs("Federal land legend") },
    FEDERAL_KINDS.filter((kind) => kind !== "federal").map((kind) =>
      h(
        "li",
        { key: kind },
        h(FederalSwatch, { kind }),
        h(
          "span",
          { className: "stress-label" },
          h("strong", { className: "federal-kind" }, tEs(FEDERAL_STYLE[kind].label)),
          tEs(": {what}, shaded with {pattern}", { what: tEs(FEDERAL_STYLE[kind].describe), pattern: tEs(FEDERAL_STYLE[kind].cue) }),
        ),
      ),
    ),
  );
}

/** The heading of the list of the plan's points on federal land. */
export const FEDERAL_POINTS_HEADING = tEs("Your points on federal land:");
export const FEDERAL_POINTS_NONE = t("None of your points is on federal land.");

/** "Stop 2 – The Mall (National Park Service)"; "Stop 2 – next to The Mall (...)" within 20 m of its edge. */
export function federalPointText(point: FederalPoint, name: string): string {
  const vars = { point: name, area: point.name, manager: tEs(point.manager) };
  return point.near ? tEs("{point} – next to {area} ({manager})", vars) : tEs("{point} – {area} ({manager})", vars);
}

/**
 * The plan's points on federal land, in words (lib/federalLand.ts federalPoints):
 * read by a screen reader and a keyboard user without the map. Null until the
 * data has come, or with no points.
 */
export function FederalPointsList({
  found,
  count,
  nameOf,
  headingId = "federal-points-heading",
}: {
  found: FederalPoint[] | null;
  count: number;
  nameOf: (index: number) => string;
  /** The list's heading id: the planner's copy (App.tsx, Points) and the Map layers sheet's each have their own. */
  headingId?: string;
}): ReactElement | null {
  if (found === null || count === 0) return null;
  if (found.length === 0) return h("p", { className: "hint federal-points" }, FEDERAL_POINTS_NONE);
  return h(
    "div",
    { className: "federal-points" },
    h("p", { id: headingId }, FEDERAL_POINTS_HEADING),
    h(
      "ul",
      { "aria-labelledby": headingId },
      ...found.map((point) => h("li", { key: point.index }, federalPointText(point, nameOf(point.index)))),
    ),
  );
}

/** What the one status line says: loading or unavailable while the switch is on, else nothing. */
export function federalStatusText(on: boolean, status: FederalStatus): string {
  if (!on) return "";
  return status === "loading" ? FEDERAL_LOADING : status === "unavailable" ? FEDERAL_UNAVAILABLE : "";
}

interface Props {
  on: boolean;
  onChange: (on: boolean) => void;
  status: FederalStatus;
  /** The plan's points on federal land, or null until the data has come. */
  points?: FederalPoint[] | null;
  /** How many points the plan has. */
  pointCount?: number;
  /** A point's name in the plan (Start, Stop 1, ..., End). */
  nameOf?: (index: number) => string;
}

/**
 * The section in the Layers sheet (lib/layerSection.ts); the caller renders it for a Mass Ride only
 * (federalShown's preset test). One row, its switch the layer's; its status line is the section's one
 * persistent role="status" element whose words change (the a11y review's N8), said open or closed. Inside:
 * the points list and the note, then, while the layer is on, its key and help (FederalKey; the owner, 2026-10-19:
 * "include the legend within the accordion settings in layers").
 */
export function FederalLandSection({ on, onChange, status, points = null, pointCount = 0, nameOf = (i) => tEs("Point {number}", { number: i + 1 }) }: Props): ReactElement {
  return h(
    LayerSection,
    {
      id: "federal",
      title: FEDERAL_HEADING,
      headingId: "federal-heading",
      className: "federal-section",
      layers: [{ key: "federal", label: FEDERAL_HEADING, on }],
      onLayers: (next: Record<string, boolean>) => onChange(next.federal),
      status: federalStatusText(on, status),
    },
    h(FederalPointsList, { found: points, count: pointCount, nameOf }),
    h("p", { className: "hint federal-note" }, `${FEDERAL_NOTE}.`),
    on && h(FederalKey, { status }),
  );
}

/**
 * The federal land section's key, while the layer is on: the four kinds in words and patterns, then the help,
 * the ownership caveat and the route's badge.
 */
function FederalKey({ status }: { status: FederalStatus }): ReactElement {
  return h(
    "div",
    { className: "federal-notes" },
    status !== "unavailable" && h(FederalLegend),
    h(Bullets, { className: "hint federal-badge", text: FEDERAL_BADGE }),
    h(Bullets, { className: "hint", text: FEDERAL_HELP }),
    h(Bullets, { className: "hint", text: FEDERAL_OWNERSHIP }),
  );
}

/**
 * The section for the ride type in use: Mass Ride's alone, null for every other
 * (OWNER-DECISIONS 324: "Federal land is probably only relevant in mass ride mode").
 * The switch's state is kept while another ride type is chosen, but nothing of it, its
 * legend, its help or the points list is shown there, and the map's layers follow
 * federalShown (federalLand.ts).
 */
export function FederalLandFor({ preset, ...props }: Props & { preset: PresetId }): ReactElement | null {
  return federalShown(preset, true) ? h(FederalLandSection, props) : null;
}
