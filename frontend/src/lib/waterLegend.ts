/**
 * The Water and restrooms section of the Map layers sheet, and the list of the
 * points along the planned route (lib/waterRestrooms.ts). Written with
 * createElement so a test renders it (as federalLegend.ts).
 *
 * The list is the layer in words: a screen-reader or keyboard rider hears every
 * fountain and restroom near the route, in riding order, with how far along and
 * how far off it is, and can add one as a stop without the map. It shows the first
 * WATER_ALONG_FIRST and a "Show all" button (the 2026-10-28 audit, P7: the fold was
 * 4.2 screens), and says a Throne's how-to once under the list (SheetNotes).
 */
import { createElement as h, useEffect, useRef, useState, type ReactElement } from "react";
import { formatDistance } from "./format.ts";
import { LayerSection } from "./layerSection.ts";
import {
  ALONG_ROUTE_TEXT,
  WATER_CAUTION,
  restroomScale,
  sheetNotes,
  waterAlongCount,
  waterAlongText,
  waterDetails,
  waterIcon,
  waterTitle,
  type WaterAlong,
  type WaterIcon,
  type WaterPrefs,
  type WaterStatus,
} from "./waterRestrooms.ts";
import { t } from "./i18n.ts";

export const WATER_HEADING = t("Water and restrooms");
/** The layer's switch and section (v0.7.0: the repair stands are drawn with it; no new switch). */
export const WATER_SWITCH = t("Water, restrooms and repair stands");
/** The section's one line in Layers; WATER_HELP is by the legend. */
export const WATER_HINT = t("Public fountains, taps, restrooms and bike repair stands, from street zoom.");
export const WATER_LOADING = t("Loading water and restrooms…");
export const WATER_UNAVAILABLE = t("Water and restrooms are unavailable for now. The map and your route are not affected.");
export const WATER_BASIC_SWITCH = t("Portable, pit and composting toilets");
export const WATER_UNTREATED_SWITCH = t("Untreated water sources (filter or treat first)");
export const WATER_HELP = t("Public drinking fountains, water taps, springs and restrooms that OpenStreetMap lists, drawn from street zoom in. Places for customers only, or private, are left out. With a route planned, the ones within {along} of it are listed in riding order under the route, each with an Add as stop button. Your choices here are kept on this device.", { along: ALONG_ROUTE_TEXT });
export const WATER_UNTREATED_HELP =
  t("Untreated water is a spring, well or tap not marked as drinkable, or a water point marked not drinkable: carry a filter or treat it before you drink.");
export const WATER_ALONG_HEADING = t("Water and restrooms along your route");
export const WATER_ALONG_NONE = t("None within {along} of your route.", { along: ALONG_ROUTE_TEXT });
export const WATER_ALONG_NO_ROUTE = t("Plan a route to list the water and restrooms along it.");

/** The legend's rows, in its order: what each icon is, then its shape in words (a cue that is not colour); the restroom sign needs none (Stephen, 2026-12-24: "it doesn't need much explaining"). */
export const WATER_LEGEND: ReadonlyArray<{ icon: WaterIcon; label: string; shape?: string }> = [
  { icon: "w-p", label: t("Drinking water"), shape: t("blue drop") },
  { icon: "w-n", label: t("Untreated water, filter or treat it first"), shape: t("brown drop struck through") },
  { icon: "t-f", label: t("Flush restroom") },
  { icon: "t-b", label: t("Portable, pit or composting toilet"), shape: t("green upright box") },
  { icon: "t-u", label: t("Restroom, type not mapped") },
  { icon: "t-f-w", label: t("A restroom with drinking water"), shape: t("its shape with a drop inside") },
];

/** The legend's swatch: the map's own icon, as an SVG of its inked pixels. */
export function WaterSwatch({ icon }: { icon: WaterIcon }): ReactElement {
  // At the screen's own pixels, so the restroom sign's figures are as clear as the map's, and as large as its.
  const raster = waterIcon(icon, Math.min(3, Math.ceil(globalThis.devicePixelRatio || 1)));
  const scale = (icon[0] === "t" ? restroomScale() : 1) / raster.pixelRatio;
  const colours = new Map<string, string>();
  for (let y = 0; y < raster.height; y++) {
    let run = 1;
    for (let x = 0; x < raster.width; x += run) {
      const at = (px: number) => raster.data.subarray((y * raster.width + px) * 4, (y * raster.width + px) * 4 + 4).join();
      // The pixels alike beside it are one stroke of the path.
      for (run = 1; x + run < raster.width && at(x + run) === at(x); ) run++;
      const [r, g, b, a] = at(x).split(",");
      if (Number(a) < 128) continue;
      const fill = `rgb(${r},${g},${b})`;
      colours.set(fill, (colours.get(fill) ?? "") + `M${x} ${y}h${run}v1h-${run}z`);
    }
  }
  return h(
    "svg",
    { width: raster.width * scale, height: raster.height * scale, shapeRendering: "crispEdges", "aria-hidden": "true", className: "water-swatch", viewBox: `0 0 ${raster.width} ${raster.height}` },
    ...[...colours].map(([fill, path], k) => h("path", { key: k, d: path, fill })),
  );
}

export function WaterLegend({ prefs }: { prefs: WaterPrefs }): ReactElement {
  const rows = WATER_LEGEND.filter(({ icon }) => (prefs.untreated || icon !== "w-n") && (prefs.basic || icon !== "t-b"));
  return h(
    "ul",
    { className: "legend water-legend", "aria-label": t("Water and restrooms legend") },
    ...rows.map(({ icon, label, shape }) =>
      h("li", { key: icon }, h(WaterSwatch, { icon }), h("span", { className: "stress-label" }, shape ? `${label}: ${shape}` : label)),
    ),
  );
}

export function waterStatusText(on: boolean, status: WaterStatus): string {
  if (!on) return "";
  return status === "loading" ? WATER_LOADING : status === "unavailable" ? WATER_UNAVAILABLE : "";
}

/** How many of the points along the route the list shows before "Show all". */
export const WATER_ALONG_FIRST = 3;

/** The notes a list says once (a Throne's how-to, an approximate pin): short on screen, whole for a screen reader. */
export function SheetNotes({ details }: { details: ReadonlyArray<readonly string[]> }): ReactElement | null {
  const notes = sheetNotes(details);
  if (notes.length === 0) return null;
  return h(
    "p",
    { className: "hint sheet-notes" },
    ...notes.flatMap(({ short, full }, i) => [
      i > 0 ? " " : null,
      h("span", { key: `s${i}`, "aria-hidden": "true" }, short),
      h("span", { key: `f${i}`, className: "visually-hidden" }, full),
    ]),
  );
}

interface AlongProps {
  /** The points along the route, or null with no route yet. */
  items: WaterAlong[] | null;
  /** Add a point as a stop; the button is left out without it. */
  onAddStop?: (item: WaterAlong) => void;
  headingId: string;
  /** The heading's level: h3 in the planner's Route section, h4 in the Map layers sheet's section. */
  level?: "h3" | "h4";
}

/** The points along the route, in words, each with an Add as stop button: the first WATER_ALONG_FIRST, then Show all. */
export function WaterAlongList({ items, onAddStop, headingId, level = "h4" }: AlongProps): ReactElement {
  const [all, setAll] = useState(false);
  // Show all goes away once pressed: the focus goes on to the first place it added, so a keyboard rider goes on from there.
  const list = useRef<HTMLUListElement | null>(null);
  useEffect(() => {
    if (all) list.current?.querySelectorAll("li")[WATER_ALONG_FIRST]?.focus();
  }, [all]);
  // The heading always, so a rider moving by headings finds the list's place even when it is empty.
  const heading = h(level, { id: headingId }, WATER_ALONG_HEADING);
  if (items === null) return h("div", { className: "water-along" }, heading, h("p", { className: "hint" }, WATER_ALONG_NO_ROUTE));
  if (items.length === 0) return h("div", { className: "water-along" }, heading, h("p", { className: "hint" }, WATER_ALONG_NONE));
  const shown = all ? items : items.slice(0, WATER_ALONG_FIRST);
  return h(
    "div",
    { className: "water-along" },
    heading,
    h("p", { className: "hint" }, waterAlongCount(items)),
    h(
      "ul",
      { "aria-labelledby": headingId, ref: list },
      ...shown.map((item) => {
        // A Throne's how-to and an approximate pin are said once, under the list.
        const said = waterAlongText(item, true);
        return h(
          "li",
          { key: item.point.id, tabIndex: -1 },
          h("span", null, said),
          onAddStop &&
            h(
              "button",
              {
                type: "button",
                className: "secondary water-add",
                "aria-label": t("Add as stop: {place} at {distance}", { place: waterTitle(item.point), distance: formatDistance(item.alongM) }),
                onClick: () => onAddStop(item),
              },
              t("Add as stop"),
            ),
        );
      }),
    ),
    shown.length < items.length &&
      h(
        "button",
        { type: "button", className: "secondary water-all", onClick: () => setAll(true) },
        t("Show all {count}", { count: items.length }),
      ),
    h(SheetNotes, { details: shown.map((item) => waterDetails(item.point)) }),
    h("p", { className: "hint" }, WATER_CAUTION),
  );
}

interface SectionProps {
  prefs: WaterPrefs;
  onChange: (prefs: WaterPrefs) => void;
  status: WaterStatus;
}

function checkbox(checked: boolean, onChange: (on: boolean) => void, label: string, className = "toggle"): ReactElement {
  return h(
    "label",
    { className },
    h("input", { type: "checkbox", checked, onChange: (event: { target: { checked: boolean } }) => onChange(event.target.checked) }),
    label,
  );
}

/**
 * The section in the Layers sheet (lib/layerSection.ts): one row, its switch the layer's, and inside, the two
 * kinds a rider may not want (basic toilets, untreated water) and one line. The status line is the section's,
 * said open or closed. The list along the route is the route's "Water and restrooms" fold; the key and the
 * longer help sit inside while the layer is on (the owner, 2026-10-19: "include the legend within the accordion
 * settings in layers").
 */
export function WaterSection({ prefs, onChange, status }: SectionProps): ReactElement {
  return h(
    LayerSection,
    {
      id: "water",
      title: WATER_SWITCH,
      headingId: "water-heading",
      className: "water-section",
      layers: [{ key: "water", label: WATER_SWITCH, on: prefs.on }],
      onLayers: (next: Record<string, boolean>) => onChange({ ...prefs, on: next.water }),
      status: waterStatusText(prefs.on, status),
    },
    h(
      "fieldset",
      { className: "water-kinds" },
      h("legend", null, t("Also show")),
      checkbox(prefs.basic, (basic) => onChange({ ...prefs, basic }), WATER_BASIC_SWITCH),
      checkbox(prefs.untreated, (untreated) => onChange({ ...prefs, untreated }), WATER_UNTREATED_SWITCH),
    ),
    h("p", { className: "hint" }, WATER_HINT),
    prefs.on && status === "ready" && h(WaterLegend, { prefs }),
    prefs.on && h(WaterLegendNotes, { prefs }),
  );
}

/** The words under the water key: what is drawn and left out, and what untreated means. */
export function WaterLegendNotes({ prefs }: { prefs: WaterPrefs }): ReactElement {
  return h(
    "div",
    { className: "water-notes" },
    h("p", { className: "hint" }, WATER_HELP),
    prefs.untreated && h("p", { className: "hint" }, WATER_UNTREATED_HELP),
  );
}
