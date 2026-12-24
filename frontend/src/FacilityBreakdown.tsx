/**
 * The route summary's facility breakdown and, when the hills slider sought
 * climbs, what that search found. A component of its own so App.tsx only
 * places it (another lane is changing App.tsx).
 */
import { useId } from "react";
import { t } from "./lib/i18n.ts";
import { formatDistance } from "./lib/format.ts";
import { avoidMetres, breakdownParts, facilityRows, type BreakdownPart } from "./lib/facilityBar.ts";
import type { RouteResponse } from "./lib/api.ts";
import { routeWarning } from "./lib/dialsPanel.ts";
import { useHighStressLanes, useStressStyle } from "./useStressStyle.ts";
import { LANE_COLOURS, ROUTE_BAND, ROUTE_LANE_DASH, ROUTE_LANE_RAIL, ROUTE_SWATCH_BAND_WIDTH, ROUTE_SWATCH_CASING_WIDTH, ROUTE_SWATCH_HEIGHT, routeCasing, routeLegend, routeMarkDash, routeMarkWidth, type RouteLaneFacility } from "./lib/routeColours.ts";
import { seekNote, tolerateNote, unratedNote } from "./lib/summary.ts";
import { tripStressSpans } from "./lib/transit.ts";
import { wholePercents } from "./lib/stressBar.ts";

/**
 * A row of a figure's list, read as label, figure, hint with a pause between
 * (the a11y review's N5: "Traffic-free pathOff-road paths...19%"). The grid puts
 * the hint back before the figure on screen (styles.css, .stress-list).
 */
const PAUSE = <span className="visually-hidden">, </span>;

/**
 * A protected or painted lane's row: the lane's mark as the route draws it (lib/mapGlue.ts, routeLaneLayers), its
 * rails either side of the line in the corridor's white band, so the key shows what to look for on the route.
 * The rails are one dashed stroke with the line's white gap over its middle, as SVG has no gap width.
 */
function RouteLaneSwatch({ facility, color, casing }: { facility: RouteLaneFacility; color: string; casing: string }) {
  const rail = ROUTE_LANE_RAIL[facility];
  const gap = 5;
  const line = (stroke: string, width: number, dash?: string) => (
    <line x1="9" y1="9" x2="27" y2="9" stroke={stroke} strokeWidth={width} strokeDasharray={dash} strokeLinecap={dash ? "butt" : "round"} />
  );
  return (
    <svg className={`route-lane-swatch route-lane-${facility}`} width="36" height={ROUTE_SWATCH_HEIGHT} aria-hidden="true">
      {line(casing, ROUTE_SWATCH_CASING_WIDTH)}
      {line(ROUTE_BAND, ROUTE_SWATCH_BAND_WIDTH)}
      {line(color, gap + 2 * rail, ROUTE_LANE_DASH[facility].map((d) => d * rail).join(" "))}
      {line(ROUTE_BAND, gap)}
      {line("#6b7280", 3)}
    </svg>
  );
}

/**
 * `part` splits it for the sidebar's layout (OWNER-DECISIONS 312): the notices (the traffic-tolerant
 * warning, the roads best avoided, what the hills search found) stay in view, and the figures (the route
 * colors and the bike facilities) sit in the "Stress and facilities" fold. The default is all of it.
 */
export function FacilityBreakdown({ route, part = "all" }: { route: RouteResponse; part?: BreakdownPart }) {
  const { figures, notices } = breakdownParts(part);
  const id = useId();
  useStressStyle(); // the route colours below follow the accessibility switch
  const showHighLanes = useHighStressLanes(); // painted lanes on LTS 4 and Avoid count as no facility unless the switch is on
  const rows = facilityRows(route.facility_m, route.stress_spans, showHighLanes);
  // What the hills slider's right half did: Mountain Goat's climb search, or "fine with hills" (242).
  const seek = seekNote(route.hills_seek) ?? tolerateNote(route.hills_tolerate);
  const avoid = avoidMetres(route.stress_m);
  const unrated = unratedNote(route);
  const warning = routeWarning(route.preset, route.dials);
  // Every colour on the map, a transit trip's later rides' included (lib/transit.ts, tripStressSpans).
  const colours = routeLegend(tripStressSpans(route));
  const casing = routeCasing();
  // Each level's share and distance in one table (intuitiveness review, 2026-11-21: the same split was shown four
  // times, the bar's text line and a second percent-only table included).
  // Whole percents that add up to 100, as the bar's are (lib/stressBar.ts wholePercents).
  const total = colours.reduce((sum, row) => sum + row.metres, 0);
  const shares = total > 0 ? wholePercents(colours.map((row) => row.metres / total)) : colours.map(() => 0);
  return (
    <>
      {figures && colours.length > 0 && (
        <figure className="stress route-colours" aria-labelledby={`${id}-colours`}>
          <figcaption id={`${id}-colours`}>{t("The route on the map, by traffic stress")}</figcaption>
          <ul className="stress-list" aria-label={t("Route color legend")}>
            {colours.map((row) => (
              <li key={row.key}>
                <svg width="36" height={ROUTE_SWATCH_HEIGHT} aria-hidden="true">
                  {/* The corridor in miniature: the casing round the white band, as the map draws the route. */}
                  <line x1="9" y1="9" x2="27" y2="9" stroke={casing} strokeWidth={ROUTE_SWATCH_CASING_WIDTH} strokeLinecap="round" />
                  <line x1="9" y1="9" x2="27" y2="9" stroke={ROUTE_BAND} strokeWidth={ROUTE_SWATCH_BAND_WIDTH} strokeLinecap="round" />
                  {row.ring && <line x1="9" y1="9" x2="27" y2="9" stroke={row.ring} strokeWidth={row.ringWidth} strokeLinecap="round" />}
                  <line x1="9" y1="9" x2="27" y2="9" stroke={row.halo} strokeWidth={row.haloWidth} strokeLinecap="round" />
                  {/* A dashed class (the concrete sidewalk's slabs, a Mass Ride band) dashed as the map draws it, in widths. */}
                  <line
                    x1="9"
                    y1="9"
                    x2="27"
                    y2="9"
                    stroke={row.color}
                    strokeWidth={row.width}
                    strokeLinecap={row.dash ? "butt" : "round"}
                    strokeDasharray={row.dash ? row.dash.map((d) => d * row.width).join(" ") : undefined}
                  />
                  {/* Avoid's white dash-dot, as the map draws it (397: not the colour alone). */}
                  {row.mark && (
                    <line
                      className="route-avoid-mark"
                      x1="9"
                      y1="9"
                      x2="27"
                      y2="9"
                      stroke={row.mark}
                      strokeWidth={routeMarkWidth(row.width)}
                      strokeDasharray={routeMarkDash(row.width)}
                    />
                  )}
                </svg>
                <span className="stress-name">{row.short}</span>
                {PAUSE}
                <span className="stress-pct">
                  {shares[colours.indexOf(row)]}% · <bdi>{formatDistance(row.metres)}</bdi>
                </span>
                {PAUSE}
                <span className="stress-label">{row.label}</span>
              </li>
            ))}
          </ul>
        </figure>
      )}
      {notices && warning && (
        <p className="notice traffic-tolerant" role="note">
          {warning}
        </p>
      )}
      {notices && avoid > 0 && (
        <p className="notice avoid" role="note">
          {t("{distance} of this route is on roads marked legal but best avoided, such as expressways and some bridge roadways. The planner uses them only where every other way is much longer.", { distance: formatDistance(avoid) })}
        </p>
      )}
      {figures && rows.length > 0 && (
        <figure className="stress facility" aria-labelledby={`${id}-facility`}>
          <figcaption id={`${id}-facility`}>{t("Bike facilities along the route")}</figcaption>
          <div className="stress-bar" aria-hidden="true">
            {rows
              .filter((r) => r.fraction > 0)
              .map((r) => (
                <span
                  key={r.key}
                  className={`stress-seg facility-seg-${r.key}`}
                  style={{ width: `${r.fraction * 100}%`, backgroundColor: r.color }}
                  title={t("{label}: {percent}%", { label: r.label, percent: r.percent })}
                />
              ))}
          </div>
          <ul className="stress-list">
            {rows.map((r) => (
              <li key={r.key}>
                {/* In the route's white band only the light map's colours show: the dark map's go in the bar's own swatch. */}
                {(r.key === "protected" || r.key === "lane") && r.color === LANE_COLOURS[r.key] ? (
                  <RouteLaneSwatch facility={r.key} color={r.color} casing={casing} />
                ) : (
                  <span className={`swatch facility-seg-${r.key}`} style={{ backgroundColor: r.color }} aria-hidden="true" />
                )}
                <span className="stress-name">{r.label}</span>
                {PAUSE}
                <span className="stress-pct">{r.percent}%</span>
                {PAUSE}
                <span className="stress-label">{r.hint}</span>
              </li>
            ))}
          </ul>
        </figure>
      )}
      {notices && seek && (
        <p className="hint seek" role="note">
          {seek}
        </p>
      )}
      {notices && unrated && (
        <p className="hint unrated" role="note">
          {unrated}
        </p>
      )}
    </>
  );
}
