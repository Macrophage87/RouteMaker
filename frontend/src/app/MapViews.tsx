/**
 * The top of the Layers sheet (the owner, 2026-12-26: "aim for simplicity and clarity. Allow complexity, but only if
 * they want it"): "Show on the map", one button a view (lib/mapViews.ts), the ride type's own first, and "Choose layers",
 * the fold every section is in. Plan can also save layers and edit the saved ones (MyMaps.tsx, loaded on first use).
 */
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Icon } from "../Icon.tsx";
import { t } from "../lib/i18n.ts";
import { BUILT_IN, MINE, savedView, viewName, type ViewId } from "../lib/mapViews.ts";
import { planScoped } from "../lib/planScope.ts";
import { PresetName } from "../lib/presetName.ts";
import { presetSaid } from "../lib/presets.ts";
import { later } from "./later.tsx";
import type { MapViews } from "./useMapViews.ts";

export const PlanMaps = later(() => import("./MyMaps.tsx").then((m) => m.PlanMaps));

/** `edit`: Plan's Save layer settings, Reset and Edit saved layers. `open`: the sheet shows; closed, a form left open goes. */
export const ViewButtons = planScoped(function ViewButtons({ views, edit, open }: { views: MapViews; edit: boolean; open: boolean }) {
  const { chosen, saved, mine, preset, pick } = views;
  const [picked, setPicked] = useState<ViewId | null>(null);
  // A new ride type: what was said of the last one is over.
  useEffect(() => setPicked(null), [preset]);
  const group = useRef<HTMLDivElement>(null);
  const id = useId();
  const choices: Array<[ViewId, string]> = [...BUILT_IN.map((view): [ViewId, string] => [view, view === "standard" ? presetSaid(preset) : viewName(view)]), ...saved.map((map): [ViewId, string] => [savedView(map.id), map.name])];
  if (mine) choices.push([MINE, viewName(MINE)]);
  const said = picked === chosen ? choices.find(([view]) => view === picked)?.[1] : undefined;
  // `quiet`: what chose it says so itself.
  const choose = (view: ViewId, quiet = false) => {
    setPicked(quiet ? null : view);
    pick(view);
  };
  return (
    <div className="map-views">
      <h3 id={id}>{t("Show on the map")}</h3>
      <div ref={group} className="map-view-grid" role="group" aria-labelledby={id} tabIndex={-1}>
        {choices.map(([view, name]) => (
          <button key={view} type="button" className="map-view" aria-pressed={view === chosen} onClick={() => choose(view)}>
            <span>
              {view === "standard" ? (
                <>
                  <small>{t("Ride type")}</small> <PresetName id={preset} />
                </>
              ) : (
                name
              )}
            </span>
            {view === chosen && <Icon name="check" size={18} />}
          </button>
        ))}
      </div>
      {/* Always in the page, so it is heard. */}
      <p className="visually-hidden" role="status">
        {said !== undefined && t("{name} is on.", { name: said })}
      </p>
      {edit && <PlanMaps views={views} open={open} choose={choose} group={group} />}
    </div>
  );
});

/** "Choose layers": one closed row over every section, `on` of them on. Not `fold` (the Mass Ride map): the sections alone. */
export const ChooseLayers = planScoped(function ChooseLayers({ fold, on, children }: { fold: boolean; on: number; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div className={fold ? "layers-fold" : undefined}>
      {fold && (
        <h3>
          <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
            <span>{t("Choose layers")}</span> <span className="layers-fold-count">{t("{n} on", { n: on })}</span>
            <span className="layers-fold-chevron" aria-hidden="true">
              <Icon name="down" size={20} />
            </span>
          </button>
        </h3>
      )}
      <div id={id} hidden={fold && !open}>
        {children}
      </div>
    </div>
  );
});
