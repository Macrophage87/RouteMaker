import { Icon } from "./Icon.tsx";
import { t } from "./lib/i18n.ts";
import type { RouteResponse } from "./lib/api.ts";
import type { IceLevel, IceMode } from "./lib/winterRoute.ts";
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
 * route is adjusted for it and how strongly ("a note that this penalty is applied, and basically how strong, with the
 * opportunity to turn it off or reduce it"), with one control: full, reduced (half the strength), off. Two lines, as
 * the owner asked ("Trim the ice card.", 2026-12-07): what is still on the route is on the map and in the cues. The
 * title and the strength follow the route shown (`route.ice`): a saved line, a followed file or a plan not yet planned
 * again says not adjusted, whatever the control. Facts, no verdict: whether to ride is the rider's. Under the title, the
 * readings behind it (`why`, lib/rideWeather.ts winterWhy), as the owner asked (2026-12-07: "there's been x inches of
 * snow in the last 24h, conditions indicate black ice possible because y").
 *
 * `onAdjust`: a saved route shown on its saved answer, not priced for the ice held (App's savedIceAsk, the owner
 * 2026-12-11: "ask if there's a winter penalty. It can use the same vias and adjust."). The card says it is not
 * adjusted and its one control is Adjust for ice, which plans it again with its own via points; the strength control
 * comes back with the plan again.
 */
export function IceCard({ mode, route, why = [], onMode, onAdjust }: { mode: IceMode; route: Pick<RouteResponse, "ice"> | null; why?: readonly string[]; onMode: (mode: IceMode) => void; onAdjust?: () => void }) {
  // Adjusted only where the server's route choice priced the ice (`ice.applied`, core/routing.py): not a Mass Ride,
  // a climb search or a plan that ran out of time, which say "not adjusted" (the review of 2026-12-09).
  const level = onAdjust || mode === "off" || route?.ice?.applied === false ? undefined : route?.ice?.level;
  const adjusted = level !== undefined;
  return (
    <section className="ice-card" aria-label={t("Ice and snow")}>
      <p className="ice-card-title">
        <Icon name="ice" size={18} />
        <span>{adjusted ? t("Route adjusted for possible ice or snow") : t("Possible ice or snow: route not adjusted")}</span>
      </p>
      {why.length > 0 && (
        <ul className="ice-card-why">
          {why.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
      {onAdjust ? (
        <div className="ice-card-modes">
          <button type="button" className="ice-card-mode" onClick={onAdjust}>
            {t("Adjust for ice")}
          </button>
        </div>
      ) : (
        <div className="ice-card-modes" role="group" aria-label={t("Adjust for ice and snow")}>
          {adjusted && <span className="ice-card-strength">{t(STRENGTH[level])}</span>}
          {MODES.map((m) => (
            <button key={m.mode} type="button" className="ice-card-mode" aria-pressed={mode === m.mode} onClick={() => onMode(m.mode)}>
              {t(m.label)}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
