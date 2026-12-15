import { SettingRow } from "./SettingRow.tsx";
import { t } from "./lib/i18n.ts";
import { EXACT_INFO, EXACT_LABEL } from "./lib/pointKinds.ts";
import { planScoped } from "./lib/planScope.ts";

/**
 * Plan's "Exact spot" box on a point's row (Stephen 2026-12-14: "We should prefer the bike infrastructure, but there
 * needs to be a mechanism to force a point"; for vias, "Exact spot to pin, given that there's now an override"):
 * ticked, the route starts, passes or ends exactly where the point sits, not on the nearest bike lane or street. One
 * box and an (i) with one sentence; Go has none.
 */
export const ExactSpot = planScoped(function ExactSpot({ id, role, checked, onToggle }: { id: string; role: string; checked: boolean; onToggle: () => void }) {
  return (
    <SettingRow className="point-exact" infoId={id} about={`${t(EXACT_LABEL)}, ${role}`} info={t(EXACT_INFO)}>
      <label className="toggle">
        <input type="checkbox" checked={checked} aria-describedby={id} onChange={onToggle} />
        {t(EXACT_LABEL)}
        {/* Which point's box, for a screen reader: every row's is otherwise named alike. */}
        <span className="visually-hidden">, {role}</span>
      </label>
    </SettingRow>
  );
});
