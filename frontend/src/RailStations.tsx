import { PENN_LABEL, type RailVisibility } from "./lib/railStations.ts";
import { LayerSection } from "./lib/layerSection.ts";
import { lazy, Suspense } from "react";
import { t } from "./lib/i18n.ts";

// The key and its help, loaded the first time they show (RailStationsLegend.tsx).
const RailStationsLegend = lazy(() => import("./RailStationsLegend.tsx").then((m) => ({ default: m.RailStationsLegend })));

interface Props {
  visibility: RailVisibility;
  onChange: (visibility: RailVisibility) => void;
}

/** Layers' one line for the section; RAIL_HELP (RailStationsLegend.tsx), by the legend, says the rest. */
export const RAIL_HINT = t("Tap a station to start, end or pass through it.");

/**
 * The Layers sheet's rail stations section (lib/layerSection.ts): one row, its switch for Metro and MARC
 * together, and inside, each one's own checkbox and one line, then the key and the longer help while either
 * is on (RailStationsLegend; the owner, 2026-10-19: "include the legend within the accordion settings in layers").
 */
export function RailStationsSection({ visibility, onChange }: Props) {
  return (
    <LayerSection
      id="rail"
      title={t("Rail stations")}
      headingId="rail-heading"
      layers={[
        { key: "metro", label: "Metro", on: visibility.metro },
        { key: "marc", label: PENN_LABEL, on: visibility.marc },
      ]}
      onLayers={(next) => onChange({ ...visibility, metro: next.metro, marc: next.marc })}
    >
      <label className="toggle">
        <input
          type="checkbox"
          checked={visibility.metro}
          onChange={(event) => onChange({ ...visibility, metro: event.target.checked })}
        />
        Metro
      </label>
      <label className="toggle">
        <input
          type="checkbox"
          checked={visibility.marc}
          onChange={(event) => onChange({ ...visibility, marc: event.target.checked })}
        />
        {t("{line}, Washington to Baltimore", { line: PENN_LABEL })}
      </label>
      <p className="hint">{RAIL_HINT}</p>
      {(visibility.metro || visibility.marc) && (
        <Suspense fallback={null}>
          <RailStationsLegend />
        </Suspense>
      )}
    </LayerSection>
  );
}
