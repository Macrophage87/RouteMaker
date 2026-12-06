import { Icon } from "./Icon.tsx";
import { t } from "./lib/i18n.ts";
import type { RouteResponse } from "./lib/api.ts";
import { iceCounts, type IceLevel, type IceMode } from "./lib/winterRoute.ts";
import "./iceCard.css";

/** How strong the adjusting is, in a word, by the level the route was planned at (routemaker/ice_spots.py LEVELS). */
const STRENGTH: Record<IceLevel, string> = { slight: "Strength: very light.", possible: "Strength: light.", likely: "Strength: medium.", expected: "Strength: strong." };
const MODES: readonly { mode: IceMode; label: string }[] = [
  { mode: "full", label: "Full" },
  { mode: "reduced", label: "Reduced" },
  { mode: "off", label: "Off" },
];

/**
 * The card before Start on a day with possible ice or snow (the owner, 2026-12-06; lib/winterRoute.ts): it says the
 * route is adjusted for it, how strongly ("a note that this penalty is applied, and basically how strong, with the
 * opportunity to turn it off or reduce it"), what that means in one line, and what is still on the route, with one
 * control: full, reduced (half the strength), off. The title and the strength follow the route shown (`route.ice`): a
 * saved line, a followed file or a plan not yet planned again says not adjusted, whatever the control. Facts, no
 * verdict: whether to ride is the rider's.
 */
export function IceCard({ mode, route, onMode }: { mode: IceMode; route: Pick<RouteResponse, "ice"> | null; onMode: (mode: IceMode) => void }) {
  const level = mode === "off" ? undefined : route?.ice?.level;
  const adjusted = level !== undefined;
  const counts = iceCounts(route);
  return (
    <section className="ice-card" aria-label={t("Ice and snow")}>
      <p className="ice-card-title">
        <Icon name="ice" size={18} />
        <span>{adjusted ? t("Route adjusted for possible ice or snow") : t("Possible ice or snow: route not adjusted")}</span>
      </p>
      {adjusted && <p className="ice-card-text">{t(STRENGTH[level])} {t("It grows with how likely ice or snow is.")}</p>}
      {adjusted && <p className="ice-card-text">{t("It avoids steep downhills and bridges where it can. They freeze first.")}</p>}
      {adjusted && counts && (counts.descents > 0 || counts.bridges > 0) && (
        <p className="ice-card-text">{t("Still on this route: steep downhills {descents}, bridges {bridges}.", { descents: counts.descents, bridges: counts.bridges })}</p>
      )}
      {adjusted && counts && counts.reports > 0 && <p className="ice-card-text">{t("Riders reported snow or ice on this route: {reports}.", { reports: counts.reports })}</p>}
      <div className="ice-card-modes" role="radiogroup" aria-label={t("Adjust for ice and snow")}>
        <span className="ice-card-modes-label" aria-hidden="true">
          {t("Adjust for ice and snow")}
        </span>
        {MODES.map((m) => (
          <button key={m.mode} type="button" role="radio" className="ice-card-mode" aria-checked={mode === m.mode} onClick={() => onMode(m.mode)}>
            {t(m.label)}
          </button>
        ))}
      </div>
    </section>
  );
}
