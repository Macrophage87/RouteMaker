/**
 * What may change a transit trip, always on the screen (the owner, 2026-12-24: one short line a fact): the warnings, an
 * elevator out first, then each of WMATA's alerts as a headline with its whole text one tap away. A sentence that says a
 * station is closed or service is cut stays under the headline, in WMATA's words (core/alert_words.py).
 */
import type { TransitAlert, TransitPlan } from "./lib/api.ts";
import { t } from "./lib/i18n.ts";
import { alertHeadline, tripNotes } from "./lib/transit.ts";

/** `parked`: first, that the trip chosen leaves your own bike at a station; Plan's list says it with the trip. */
export function TransitWarnings({ plan, parked = false }: { plan: TransitPlan; parked?: boolean }) {
  const flag = parked && plan.options.find((option) => option.chosen)?.parked_note;
  const warnings = [...new Set([...(flag ? [flag] : []), ...(plan.live?.warnings ?? []), ...tripNotes(plan).shown])];
  if (warnings.length === 0) return null;
  return (
    <ul className="transit-warnings notice" role="list" aria-label={t("Warnings")}>
      {warnings.map((warning) => (
        <li key={warning}>{warning}</li>
      ))}
    </ul>
  );
}

export function TransitAlerts({ plan }: { plan: TransitPlan }) {
  const { live } = plan;
  // An older plan has the texts alone: each whole, as it was.
  const alerts: TransitAlert[] = live?.alert_items ?? live?.alerts.map((text) => ({ text, lines: [], kinds: [], keep: [text] })) ?? [];
  if (!live || alerts.length === 0) return null;
  return (
    <ul className="service-alerts" role="list">
      {alerts.map((alert) => {
        const head = (
          <span>
            <strong>{alertHeadline(alert)}</strong> · {t("live")}
          </span>
        );
        // Nothing left to open where the whole text already shows.
        const whole = alert.keep.length === 0 || alert.keep.join(" ") !== alert.text;
        return (
          <li key={alert.text}>
            {whole ? (
              <details>
                <summary>{head}</summary>
                <p>{alert.text}</p>
                <p className="hint">{live.credit}</p>
              </details>
            ) : (
              <p>{head}</p>
            )}
            {alert.keep.map((sentence) => (
              <p key={sentence} className="alert-kept">
                {sentence}
              </p>
            ))}
          </li>
        );
      })}
    </ul>
  );
}
