// The Layers sheet's rail stations key and help (RailStations.tsx RailStationsSection), loaded the first time
// the key shows, so the first load does not carry it.
import { METRO_LINES, PENN_LABEL } from "./lib/railStations.ts";
import { PENN_COLOUR } from "./lib/railData.ts";
import { OTHER_RAIL, OUTLINE } from "./lib/stationIcons.ts";
import { docksSeen, onStopsSeen, trolleysSeen } from "./lib/transitStops.ts";
import { useSyncExternalStore, type ReactNode } from "react";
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

/** The map's bus tile (transitStops.ts busIcon): its tile `tile`, its bus the panel. */
function BusSwatch({ tile }: { tile: string }) {
  return (
    <>
      <rect x="0" y="0" width="16" height="16" rx="3.5" style={{ fill: tile }} />
      <g style={{ fill: "var(--bg)" }}>
        <path
          fillRule="evenodd"
          d="M4.8 2.4h6.4a1.4 1.4 0 0 1 1.4 1.4V12H3.4V3.8a1.4 1.4 0 0 1 1.4-1.4ZM4.6 4.4h6.8v3.4H4.6ZM5.6 3.1h4.8v.7H5.6ZM5.4 9.1a.8.8 0 1 0 0 1.6.8.8 0 1 0 0-1.6ZM10.6 9.1a.8.8 0 1 0 0 1.6.8.8 0 1 0 0-1.6Z"
        />
        <rect x="4.2" y="11" width="2" height="2.6" rx="0.6" />
        <rect x="9.8" y="11" width="2" height="2.6" rx="0.6" />
      </g>
    </>
  );
}

export const RAIL_HELP = [
  t("Bike routes use the elevator, or the nearest entrance."),
  t("Station cards link to WMATA or MARC pages."),
  t("Road info lists the nearest station or bus stop."),
];

/** The rail stations section's key and help (moved from Layers, the owner's "less wordy", 2026-10-12). */
export function RailStationsLegend() {
  const metro = Object.values(METRO_LINES);
  const docks = useSyncExternalStore(onStopsSeen, docksSeen);
  const trolleys = useSyncExternalStore(onStopsSeen, trolleysSeen);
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
        {trolleys && (
          <Row label={t("Trolley stop")}>
            <rect x="0.6" y="0.6" width="14.8" height="14.8" rx="3" fill={OTHER_RAIL} style={RING} strokeWidth="1.2" />
            <path d="M5.6 2.8h4.8M8 2.8V5M5.8 11.8 4.6 13.4M10.2 11.8l1.2 1.6" stroke={OUTLINE} strokeWidth="0.9" strokeLinecap="round" />
            <path
              fillRule="evenodd"
              d="M6.1 4.3h3.8a1.8 1.8 0 0 1 1.8 1.8v4.1A1.8 1.8 0 0 1 9.9 12H6.1a1.8 1.8 0 0 1-1.8-1.8V6.1a1.8 1.8 0 0 1 1.8-1.8ZM5.5 5.8h5v2.7h-5ZM8 9.3a.9.9 0 1 0 0 1.8.9.9 0 1 0 0-1.8Z"
              fill={OUTLINE}
            />
          </Row>
        )}
        <Row label={t("Bus stop")}>
          <BusSwatch tile="var(--rail-ring)" />
        </Row>
        <Row label={t("Commuter bus stop (closest zoom)")}>
          <BusSwatch tile="var(--commuter-tile)" />
        </Row>
        {docks && (
          <Row label={t("Ferry dock")}>
            <rect width="16" height="16" rx="3.5" style={{ fill: "var(--dock-tile)" }} />
            <path d="M2 9h12l-2.2 4H4.2ZM4 5.4h3V2.6h2v2.8h3v2.8H4Z" style={{ fill: "var(--bg)" }} />
          </Row>
        )}
        <Row label={t("Elevator, the way in with a bike (street zoom)")}>
          <rect x="0.5" y="0.5" width="15" height="15" fill={OUTLINE} stroke="#fff" />
          <path d="M8 2.1 4 7.2h8ZM8 13.9 4 8.8h8Z" fill="#fff" />
        </Row>
        <Row label={t("Stairs or escalator entrance (closer in)")}>
          <circle cx="8" cy="8" r="4" fill="#6b7280" fillOpacity="0.7" stroke="#fff" />
        </Row>
      </ul>
      {RAIL_HELP.map((line) => (
        <p key={line} className="hint">
          {line}
        </p>
      ))}
    </>
  );
}
