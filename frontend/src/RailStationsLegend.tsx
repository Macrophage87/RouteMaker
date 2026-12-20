// The Layers sheet's rail stations key and help (RailStations.tsx RailStationsSection), loaded the first time
// the key shows, so the first load does not carry it.
import { METRO_LINES, PENN_LABEL } from "./lib/railStations.ts";
import { PENN_COLOUR } from "./lib/railData.ts";
import { OUTLINE } from "./lib/stationIcons.ts";
import type { ReactNode } from "react";
import { t } from "./lib/i18n.ts";

// The map's icons are ringed in OUTLINE, for the light base map; the legend
// sits on the panel, which is dark in the dark theme, so its ring follows the
// theme (--rail-ring in styles.css).
const RING = { stroke: "var(--rail-ring)" };

/** One wedge of a legend pie, as an SVG path: wedge k of n, clockwise from twelve o'clock. */
function wedge(k: number, n: number, c: number, r: number): string {
  const at = (i: number) => {
    const a = (2 * Math.PI * i) / n;
    return `${(c + r * Math.sin(a)).toFixed(2)} ${(c - r * Math.cos(a)).toFixed(2)}`;
  };
  return `M ${c} ${c} L ${at(k)} A ${r} ${r} 0 0 1 ${at(k + 1)} Z`;
}

function Swatch({ colours, square = false }: { colours: readonly string[]; square?: boolean }) {
  const size = 16;
  const c = size / 2;
  const r = c - 1;
  // Drawn inside a Row's 16 px icon.
  return square ? (
    <rect x="1.5" y="1.5" width={size - 3} height={size - 3} fill={colours[0]} style={RING} strokeWidth="1.5" />
  ) : colours.length === 1 ? (
    <circle cx={c} cy={c} r={r - 0.5} fill={colours[0]} style={RING} strokeWidth="1.5" />
  ) : (
    <>
      {colours.map((colour, k) => (
        <path key={k} d={wedge(k, colours.length, c, r)} fill={colour} stroke="#ffffff" strokeWidth="1" />
      ))}
      <circle cx={c} cy={c} r={r - 0.5} fill="none" style={RING} strokeWidth="1.5" />
    </>
  );
}

/**
 * A sample other-rail station's line colours (the T's Red, Blue and Silver): after a rebuild every line has one,
 * so the key shows a split diamond rather than the fallback green (stationIcons.ts OTHER_RAIL).
 */
const DIAMOND_SAMPLE = ["#FB1303", "#00E9FF", "#DBDBDB"] as const;

/** Wedge k of n of a diamond of half-diagonal r at (c, c), clockwise from twelve o'clock, as the map's diamondIcon. */
function diamondWedge(k: number, n: number, c: number, r: number): string {
  const at = (a: number) => {
    const s = Math.sin(a);
    const co = Math.cos(a);
    const d = r / (Math.abs(s) + Math.abs(co));
    return `${(c + d * s).toFixed(2)} ${(c - d * co).toFixed(2)}`;
  };
  const a0 = (2 * Math.PI * k) / n;
  const a1 = (2 * Math.PI * (k + 1)) / n;
  // The diamond's corners (twelve, three, six, nine o'clock) that fall inside the wedge.
  const corners = [1, 2, 3].map((q) => (q * Math.PI) / 2).filter((a) => a > a0 + 1e-9 && a < a1 - 1e-9);
  return `M ${c} ${c} L ${[a0, ...corners, a1].map(at).join(" L ")} Z`;
}

/** A key row whose swatch is drawn here: `children` inside a 16 px icon, then its words. */
function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <li>
      <svg width="16" height="16" aria-hidden="true" className="rail-swatch">
        {children}
      </svg>
      <span className="stress-label">{label}</span>
    </li>
  );
}

export const RAIL_HELP =
  t("The route uses a station's elevator, or its nearest entrance where none is listed. The station's card also links to its WMATA page or the MARC Penn Line timetable, and the road info panel offers them for a station nearby. That panel offers a bus stop nearby too, with its times.");

/** The rail stations section's key and help (moved from Layers, the owner's "less wordy", 2026-10-12). */
export function RailStationsLegend() {
  const metro = Object.values(METRO_LINES);
  return (
    <>
      <ul className="legend rail-legend" aria-label={t("Rail stations legend")}>
        {metro.map((line) => (
          <Row key={line.key} label={t("{line} line", { line: t(line.label) })}>
            <Swatch colours={[line.color]} />
          </Row>
        ))}
        <Row label={t("{line} (square)", { line: PENN_LABEL })}>
          <Swatch colours={[PENN_COLOUR]} square />
        </Row>
        <Row label={t("Several lines: one slice each")}>
          <Swatch colours={[METRO_LINES.red.color, METRO_LINES.blue.color, METRO_LINES.orange.color]} />
        </Row>
        <Row label={t("Other rail (diamond)")}>
          {DIAMOND_SAMPLE.map((colour, k) => (
            <path key={k} d={diamondWedge(k, DIAMOND_SAMPLE.length, 8, 6.5)} fill={colour} stroke="#ffffff" strokeWidth="1" />
          ))}
          <path d="M8 1.5 14.5 8 8 14.5 1.5 8Z" fill="none" style={RING} strokeWidth="1.5" />
        </Row>
        <Row label={t("Bus stop (ring)")}>
          <circle cx="8" cy="8" r="4" style={{ ...RING, fill: "var(--bg)" }} strokeWidth="2" />
        </Row>
        <Row label={t("Elevator, the way in with a bike (street zoom)")}>
          <rect x="0.5" y="0.5" width="15" height="15" fill={OUTLINE} stroke="#fff" />
          <path d="M8 2.6 4.8 7h6.4ZM8 13.4 4.8 9h6.4Z" fill="#fff" />
        </Row>
        <Row label={t("Stairs or escalator entrance (closer in)")}>
          <circle cx="8" cy="8" r="4" fill="#6b7280" fillOpacity="0.7" stroke="#fff" />
        </Row>
      </ul>
      <p className="hint">{RAIL_HELP}</p>
    </>
  );
}
