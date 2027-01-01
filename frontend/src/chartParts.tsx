/**
 * What the route chart (ElevationChart.tsx) and a Mass Ride's three charts (MassRideCharts.tsx) share:
 * the viewBox's width and plot edges, so every chart is drawn on the same distance axis; the patterns
 * that keep colour from being the only cue; the junction marker shapes; the elevation axis's figures;
 * and the tables behind "... as tables", the pictures' text alternative.
 */
import type { ReactNode } from "react";
import type { RouteProfile, RouteResponse } from "./lib/api.ts";
import { ratedDotFill, ratedLevelText } from "./lib/ratedDot.ts";
import { NOTE_ICONS, type NoteIcon } from "./lib/routeNotes.ts";
import type { IconStyle } from "./lib/iconStyle.ts";
import { NOTO_ICON_URLS } from "./app/iconArt.tsx";
import {
  AVOID_FRAME,
  FLOW_BANDS,
  bottleneckRows,
  calmRows,
  climbRows,
  crossingCaption,
  crossingRows,
  crossingsPartial,
  elevationWords,
  usableCalm,
  type ChartKind,
  type CorkerLoad,
} from "./lib/profileChart.ts";
import { t, tEs } from "./lib/i18n.ts";
import { metricFirst } from "./lib/units.ts";

export const WIDTH = 360;
export const LEFT = 46;
export const RIGHT = WIDTH - 8;

/** The patterns' ink: translucent so it shows on every band colour. */
export const INK = "rgba(255,255,255,0.55)";
export const DARK_INK = "rgba(20,24,32,0.55)";

/** The grade bands' patterns over the amber: `${uid}-dots` (5% to 8%) and `${uid}-hatch` (8% or more). */
export function GradePatterns({ uid }: { uid: string }): ReactNode {
  return (
    <>
      {/* 5% to 8%: sparse dark dots over the amber (the a11y review's S2: the amber alone is 1.3:1 on the light theme's grey). */}
      <pattern id={`${uid}-dots`} width="4" height="4" patternUnits="userSpaceOnUse">
        <circle cx="2" cy="2" r="0.8" fill="#1b1e24" fillOpacity="0.75" />
      </pattern>
      {/* 8% or more: dark diagonal lines over the amber. */}
      <pattern id={`${uid}-hatch`} width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
        <line x1="0" y1="0" x2="0" y2="5" stroke="#1b1e24" strokeWidth="2" />
      </pattern>
    </>
  );
}

/** The riders bands' patterns, `${uid}-flow-<pattern>` (332). */
export function FlowPatterns({ uid }: { uid: string }): ReactNode {
  return (
    <>
      {FLOW_BANDS.map((band) => (
        <pattern key={band.index} id={`${uid}-flow-${band.pattern}`} width="6" height="6" patternUnits="userSpaceOnUse">
          {band.pattern === "crosshatch" && <path d="M0 0L6 6M6 0L0 6" stroke={INK} strokeWidth="1.2" />}
          {band.pattern === "diagonal" && <path d="M-1 5L5 -1M2 8L8 2" stroke={DARK_INK} strokeWidth="1.4" />}
          {band.pattern === "dots" && <circle cx="3" cy="3" r="1.1" fill={INK} />}
          {band.pattern === "horizontal" && <path d="M0 1.5H6M0 4.5H6" stroke={INK} strokeWidth="1" />}
        </pattern>
      ))}
    </>
  );
}

/** Avoid's texture (397): dark chevrons on magenta, its own, not the bottleneck's cross-hatch. */
export function AvoidPattern({ uid }: { uid: string }): ReactNode {
  return (
    <pattern id={`${uid}-avoid`} width="8" height="6" patternUnits="userSpaceOnUse">
      <path d="M0 5L4 1L8 5" stroke={AVOID_FRAME} strokeOpacity="0.7" strokeWidth="1.3" fill="none" />
    </pattern>
  );
}

export function feet(m: number): string {
  return elevationWords(m).split(" (")[0];
}

export function metres(m: number): string {
  const text = elevationWords(m);
  return `(${text.split(" (")[1] ?? ""}`;
}

export function capitalise(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/**
 * A rated junction's dot, as on the map (lib/intersectionMarkers ratedDotSvg): small, its level's stress colour inside a white
 * ring with a dark edge, no number on it (the owner, 2026-11-20: "Just colors as small dots"); the level is its name.
 */
export function RatedDot({ level, x, y, r = 4.5 }: { level: number; x: number; y: number; r?: number }): ReactNode {
  return (
    <g className="rated-dot" role="img" aria-label={ratedLevelText(level)}>
      <circle cx={x} cy={y} r={r} fill="#ffffff" stroke="#111111" strokeWidth="1" />
      <circle cx={x} cy={y} r={r * 0.72} fill={ratedDotFill(level)} />
    </g>
  );
}

/** The estimated level each of the planner's severities stands for: orange is an LTS 3 junction, red an LTS 4 one. */
export const ESTIMATED_LEVEL = { orange: 3, red: 4 } as const;

/** The level a junction's mark shows: the riders' rating where there is one, else the planner's estimate. */
export function junctionLevel(severity: "orange" | "red", rated?: number | null): number {
  return rated ?? ESTIMATED_LEVEL[severity];
}

/** The dark edge every junction mark has, so its colour holds on the grey chart. */
const MARK_EDGE = "#1c1917";

/** A junction mark's outline about (x, y), `s` its half width: a triangle below level 4, a diamond at 4 and above. */
export function junctionMarkPath(level: number, x: number, y: number, s = 6): string {
  if (level >= 4) {
    const d = s * 1.15;
    return `M${x} ${y - d} L${x + d} ${y} L${x} ${y + d} L${x - d} ${y} Z`;
  }
  return `M${x} ${y - s} L${x + s} ${y + s * 0.85} L${x - s} ${y + s * 0.85} Z`;
}

/**
 * A junction's mark in its stress colour (the owner, 2026-12-12: "keep the true colors, basically LTS 3 and 3.5 get the
 * triangle, LTS 4+ gets the diamond. I like the hollow."): a triangle for LTS 3 to 3.5, a diamond for LTS 4 and above;
 * filled where riders rated it, hollow (white inside, a thick ring in the colour) where the planner estimated it.
 */
export function JunctionMark({ level, rated, x, y, s = 6 }: { level: number; rated: boolean; x: number; y: number; s?: number }): ReactNode {
  const d = junctionMarkPath(level, x, y, s);
  const colour = ratedDotFill(level);
  const shape = level >= 4 ? "diamond" : "triangle";
  if (rated) {
    return (
      <g className={`junction-mark junction-mark-rated junction-mark-${shape}`} role="img" aria-label={ratedLevelText(level)}>
        {/* A white halo under the dark edge, so a dark fill (LTS 4.5) still shows on the dark chart. */}
        <path className="junction-mark-halo" d={d} fill="none" stroke="#ffffff" strokeWidth="3.5" strokeLinejoin="round" />
        <path d={d} fill={colour} stroke={MARK_EDGE} strokeWidth="1" strokeLinejoin="round" />
      </g>
    );
  }
  // The ring's thick stroke sits half outside the outline: a smaller outline keeps it the filled mark's size.
  const ring = junctionMarkPath(level, x, y, s * 0.85);
  return (
    <g className={`junction-mark junction-mark-estimated junction-mark-${shape}`} role="img" aria-label={level >= 4 ? t("Estimated LTS 4 or more") : t("Estimated LTS 3 to 3.5")}>
      <path d={ring} fill="none" stroke={MARK_EDGE} strokeWidth="4.5" strokeLinejoin="round" />
      <path d={ring} fill="#ffffff" stroke={colour} strokeWidth="2.5" strokeLinejoin="round" />
    </g>
  );
}

/** A junction's marker: its level's shape, filled where the raters set its level and hollow where the planner estimated it, or a dot where it is major only for its busy road. */
export function CrossingMarker({ severity, x, y, rated }: { severity: "orange" | "red" | null; x: number; y: number; rated?: number | null }): ReactNode {
  if (severity === null) return <circle className="pc-dot" cx={x} cy={y} r="3.5" />;
  if (rated != null) return <JunctionMark level={rated} rated x={x} y={y} />;
  return <JunctionMark level={ESTIMATED_LEVEL[severity]} rated={false} x={x} y={y} />;
}

/** A key's small picture of a junction mark. */
function KeyMark({ level, rated }: { level: number; rated: boolean }): ReactNode {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true">
      <JunctionMark level={level} rated={rated} x={12} y={level >= 4 ? 12 : 13} s={level >= 4 ? 8.5 : 9} />
    </svg>
  );
}

/**
 * The junction marks' key: the triangle and the diamond, each drawn as it shows on this chart (filled, hollow or both),
 * a line saying filled is rated and hollow estimated, and the dot.
 */
export function JunctionKey({
  triangle = true,
  diamond = true,
  rated = true,
  estimated = true,
  dot = true,
}: {
  triangle?: boolean;
  diamond?: boolean;
  rated?: boolean;
  estimated?: boolean;
  dot?: boolean;
}): ReactNode {
  const forms = [...(rated ? [true] : []), ...(estimated ? [false] : [])];
  return (
    <>
      {triangle && forms.length > 0 && (
        <li>
          {forms.map((r) => (
            <KeyMark key={String(r)} level={3} rated={r} />
          ))}
          {t("LTS 3 to 3.5 junction (triangle)")}
        </li>
      )}
      {diamond && forms.length > 0 && (
        <li>
          {forms.map((r) => (
            <KeyMark key={String(r)} level={4} rated={r} />
          ))}
          {t("LTS 4 or more junction (diamond)")}
        </li>
      )}
      {(triangle || diamond) && forms.length > 0 && <li>{t("Filled: rated by riders. Hollow: estimated.")}</li>}
      {dot && (
        <li>
          <svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="12" cy="12" r="6" className="pc-dot" />
          </svg>
          {t("Busy road crossed or joined (dot)")}
        </li>
      )}
    </>
  );
}

/**
 * The climbs, and on a Mass Ride the bottlenecks and the intersections (with the corker load at
 * each), as tables: the pictures' text alternative.
 */
export function Tables({
  profile,
  kind,
  spans,
  total,
  load = null,
}: {
  profile: RouteProfile;
  kind: ChartKind;
  spans: RouteResponse["stress_spans"];
  total: number;
  load?: CorkerLoad | null;
}) {
  const rows = climbRows(profile, kind, spans);
  const calm = kind === "stress" ? usableCalm(profile) : null;
  const calmTable = calm ? calmRows(profile, calm, total) : [];
  const bottlenecks = kind === "mass" ? bottleneckRows(profile) : [];
  const crossings = kind === "mass" ? crossingRows(profile, load) : [];
  const checked = profile.crossings !== null && profile.crossings !== undefined;
  return (
    <div className="pc-tables">
      {rows.length === 0 ? (
        <p className="hint">{t("No sustained climbs on this route.")}</p>
      ) : (
        <div className="pc-table-wrap">
          <table className="pc-table">
            <caption>{t("Climbs, in the order ridden")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("Start")}</th>
                <th scope="col">{t("Length")}</th>
                <th scope="col">{t("Gain")}</th>
                <th scope="col">{t("Average grade")}</th>
                <th scope="col">{t("Maximum grade")}</th>
                <th scope="col">{t("Stress")}</th>
                {kind === "mass" && <th scope="col">{t("Capacity drop")}</th>}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, i) => (
                <tr key={i}>
                  <th scope="row">{row.start}</th>
                  <td>{row.length}</td>
                  <td>{row.gain}</td>
                  <td>{row.average}</td>
                  <td>{row.maximum}</td>
                  <td>{row.stress}</td>
                  {kind === "mass" && <td>{row.capacity}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {calm && (
        <div className="pc-table-wrap">
          <table className="pc-table">
            <caption>{metricFirst() ? t("Rolling stress, calm km per km over the mile around each point") : t("Rolling stress, calm miles per mile over the mile around each point")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("At")}</th>
                <th scope="col">{metricFirst() ? t("Calm km per km") : t("Calm miles per mile")}</th>
                <th scope="col">{t("Reads as")}</th>
                <th scope="col">{t("Junctions to watch since the row before")}</th>
              </tr>
            </thead>
            <tbody>
              {calmTable.map((row, i) => (
                <tr key={i}>
                  <th scope="row">{row.at}</th>
                  <td>{row.value}</td>
                  <td>{row.reads}</td>
                  <td>{row.junctions}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {kind === "mass" &&
        (bottlenecks.length === 0 ? (
          <p className="hint">{t("No bottlenecks (under 60 riders per minute) where the width is known.")}</p>
        ) : (
          <div className="pc-table-wrap">
            <table className="pc-table">
              <caption>{t("Bottlenecks, under 60 riders per minute, in the order ridden")}</caption>
              <thead>
                <tr>
                  <th scope="col">{t("Start")}</th>
                  <th scope="col">{t("Length")}</th>
                  <th scope="col">{t("Lowest riders per minute")}</th>
                </tr>
              </thead>
              <tbody>
                {bottlenecks.map((row, i) => (
                  <tr key={i}>
                    <th scope="row">{row.start}</th>
                    <td>{row.length}</td>
                    <td>{row.lowest}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
      {kind === "mass" &&
        (!checked ? (
          <p className="hint">{t("Major intersections were not checked for this route.")}</p>
        ) : crossings.length === 0 ? (
          <p className="hint">
            {crossingsPartial(profile)
              ? tEs("No higher or very high stress junctions on this route; the other busy-road intersections were not checked, so there may be some.")
              : tEs("No major intersections on this route.")}
          </p>
        ) : (
          <div className="pc-table-wrap">
            <table className="pc-table">
              <caption>{crossingCaption(profile)}</caption>
              <thead>
                <tr>
                  <th scope="col">{t("At")}</th>
                  <th scope="col">{t("Street")}</th>
                  <th scope="col">{t("Marker")}</th>
                  <th scope="col">{t("Corkers")}</th>
                  {load && <th scope="col">{t("Corkers held at once when the head reaches it")}</th>}
                </tr>
              </thead>
              <tbody>
                {crossings.map((row, i) => (
                  <tr key={i}>
                    <th scope="row">{row.mile}</th>
                    <td>{row.street}</td>
                    <td>{row.marker}</td>
                    <td>{row.corkers}</td>
                    {load && <td>{row.load}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
    </div>
  );
}

/**
 * A stop: its icon (Noto or the phone's emoji, as on the map), or its number where it has none, on a disc of the panel
 * with an edge, so it reads over any colour. Ride's graph draws it in its turns' row (AheadGraph.tsx), Plan's chart in
 * its junction markers' row (ElevationChart.tsx). `small` is Plan's size, its type to match.
 */
export function StopMark({ number, icon, cx, cy, r, iconStyle, small = false }: { number: number | null; icon: NoteIcon | null; cx: number; cy: number; r: number; iconStyle: IconStyle; small?: boolean }) {
  return (
    <g className={small ? "ride-ahead-stop pc-stop" : "ride-ahead-stop"}>
      <circle cx={cx} cy={cy} r={r} className="ride-ahead-stop-disc" />
      {icon ? (
        iconStyle === "emoji" ? (
          <text x={cx} y={cy + (small ? (r * 5) / 11 : 5)} textAnchor="middle" className="ride-ahead-stop-emoji">
            {NOTE_ICONS[icon]}
          </text>
        ) : (
          <image href={NOTO_ICON_URLS[icon]} x={cx - r + 2} y={cy - r + 2} width={2 * r - 4} height={2 * r - 4} />
        )
      ) : (
        <text x={cx} y={cy + (small ? (r * 4.5) / 11 : 4.5)} textAnchor="middle" className="ride-ahead-stop-number">
          {number ?? ""}
        </text>
      )}
    </g>
  );
}
