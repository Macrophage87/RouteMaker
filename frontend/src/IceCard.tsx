import { Icon } from "./Icon.tsx";
import { t } from "./lib/i18n.ts";
import type { RouteResponse } from "./lib/api.ts";
import { iceCounts } from "./lib/winterRoute.ts";
import { later } from "./app/later.tsx";
import type { Map as MapLibreMap } from "maplibre-gl";
import "./iceCard.css";

// Riders' snow and ice reports on the map (app/WinterMarks.ts), a part of its own so neither this nor the first load carries it twice.
const WinterMarks = later(() => import("./app/WinterMarks.ts").then((m) => m.WinterMarks));

/**
 * The card before Start on a day with possible ice or snow (the owner, 2026-12-06; lib/winterRoute.ts): it says the
 * route is adjusted for it, what that means in one line, and what is still on the route, with one switch to turn the
 * adjusting off (and back on). The title follows the route shown (`adjusted`): a saved line, a followed file or a plan
 * not yet planned again says not adjusted, whatever the switch. Facts, no verdict: whether to ride is the rider's.
 */
export function IceCard({ on, adjusted = on, route, onToggle, getMap }: { on: boolean; adjusted?: boolean; route: Pick<RouteResponse, "ice"> | null; onToggle: (on: boolean) => void; getMap?: () => MapLibreMap | null }) {
  const counts = iceCounts(route);
  return (
    <section className="ice-card" aria-label={t("Ice and snow")}>
      {/* Riders' snow and ice reports on the map while this card shows (app/WinterMarks.ts). */}
      {getMap && <WinterMarks getMap={getMap} />}
      <p className="ice-card-title">
        <Icon name="ice" size={18} />
        <span>{adjusted ? t("Route adjusted for possible ice or snow") : t("Possible ice or snow: route not adjusted")}</span>
      </p>
      {adjusted && <p className="ice-card-text">{t("It avoids steep downhills and bridges where it can. They freeze first.")}</p>}
      {adjusted && counts && (counts.descents > 0 || counts.bridges > 0) && (
        <p className="ice-card-text">{t("Still on this route: steep downhills {descents}, bridges {bridges}.", { descents: counts.descents, bridges: counts.bridges })}</p>
      )}
      {adjusted && counts && counts.reports > 0 && <p className="ice-card-text">{t("Riders reported snow or ice on this route: {reports}.", { reports: counts.reports })}</p>}
      <button type="button" role="switch" className="switch" aria-checked={on} onClick={() => onToggle(!on)}>
        <span className="switch-label">{t("Adjust for ice and snow")}</span>
        <span className="switch-state" aria-hidden="true">
          {on ? t("On") : t("Off")}
        </span>
      </button>
    </section>
  );
}
