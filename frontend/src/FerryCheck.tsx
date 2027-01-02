import { useRef } from "react";
import type { RouteResponse } from "./lib/api.ts";
import { offersAvoidFerries, type Dials } from "./lib/dials.ts";
import { t } from "./lib/i18n.ts";
import { planScoped } from "./lib/planScope.ts";
import type { PresetId } from "./lib/presets.ts";

interface Props {
  preset: PresetId;
  dials: Dials;
  /** The route shown, or null while there is none. */
  route: RouteResponse | null;
  onCommit: (dials: Dials) => void;
}

/**
 * Plan's "Avoid ferries" (the owner, 2027-01-02: "There should be an 'avoid ferries' check if it's a possibility"): only
 * on a trip whose route rides a ferry or had one left out, or while it is on.
 */
export const FerryCheck = planScoped(function FerryCheck({ preset, dials, route, onCommit }: Props) {
  const on = dials.avoidFerries === true;
  // Kept while the next route is planned, so the box just pressed stays under the finger.
  const possible = useRef(false);
  if (route) possible.current = Boolean(route.ferries) || route.dials?.avoid_ferries === true;
  if (!offersAvoidFerries(preset) || !(on || possible.current)) return null;
  const needed = on && route?.dials?.avoid_ferries === true && route.ferries?.needed === true;
  return (
    <div className="ferry-check">
      <label className="toggle">
        <input
          type="checkbox"
          checked={on}
          onChange={(event) => {
            const { avoidFerries: _off, ...rest } = dials;
            onCommit(event.target.checked ? { ...rest, avoidFerries: true } : rest);
          }}
        />
        {t("Avoid ferries")}
      </label>
      <p className="hint" role="status">
        {needed && t("No way without a ferry.")}
      </p>
    </div>
  );
});
