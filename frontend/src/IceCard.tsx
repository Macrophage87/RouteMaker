import { Icon } from "./Icon.tsx";
import { t } from "./lib/i18n.ts";
import "./iceCard.css";

/**
 * The card before Start on a day with possible ice or snow (the owner, 2026-12-06; lib/winterRoute.ts): it says the
 * route is adjusted for it, what that means in one line, and what is still on the route, with one switch to turn the
 * adjusting off (and back on). Facts, no verdict: whether to ride is the rider's.
 */
export function IceCard({ on, counts, onToggle }: { on: boolean; counts: { descents: number; bridges: number } | null; onToggle: (on: boolean) => void }) {
  return (
    <section className="ice-card" aria-label={t("Ice and snow")}>
      <p className="ice-card-title">
        <Icon name="ice" size={18} />
        <span>{on ? t("Route adjusted for possible ice or snow") : t("Possible ice or snow: route not adjusted")}</span>
      </p>
      {on && <p className="ice-card-text">{t("It avoids steep downhills and bridges where it can. They freeze first.")}</p>}
      {on && counts && (counts.descents > 0 || counts.bridges > 0) && (
        <p className="ice-card-text">{t("Still on this route: steep downhills {descents}, bridges {bridges}.", { descents: counts.descents, bridges: counts.bridges })}</p>
      )}
      <button type="button" role="switch" className="switch" aria-checked={on} onClick={() => onToggle(!on)}>
        <span className="switch-label">{t("Adjust for ice and snow")}</span>
        <span className="switch-state" aria-hidden="true">
          {on ? t("On") : t("Off")}
        </span>
      </button>
    </section>
  );
}
