/**
 * What may change a transit trip, always on the screen (the owner, 2026-12-24: one short line a fact): the warnings, an
 * elevator out first, then each of WMATA's alerts as a headline with its whole text one tap away. A sentence that says a
 * station is closed or service is cut stays under the headline, in WMATA's words (core/alert_words.py).
 */
import type { TransitAlert, TransitPlan } from "./lib/api.ts";
import { t } from "./lib/i18n.ts";
import { serverSaid } from "./lib/serverSaid.ts";
import { alertHeadline, tripNotes } from "./lib/transit.ts";

/** `parked`: first, that the trip chosen leaves your own bike at a station; Plan's list says it with the trip. */
export function TransitWarnings({ plan, parked = false }: { plan: TransitPlan; parked?: boolean }) {
  const flag = parked && plan.options.find((option) => option.chosen)?.parked_note;
  const warnings = [...new Set([...(flag ? [flag] : []), ...(plan.live?.warnings ?? []).map(serverSaid), ...tripNotes(plan).shown])];
  if (warnings.length === 0) return null;
  return (
    <ul className="transit-warnings notice" role="list" aria-label={t("Warnings")}>
      {warnings.map((warning) => (
        <li key={warning}>{warning}</li>
      ))}
    </ul>
  );
}

/** The trip's alerts; an older plan has the texts alone: each whole, as it was. */
const alertsOf = ({ live }: TransitPlan): TransitAlert[] => live?.alert_items ?? live?.alerts.map((text) => ({ text, lines: [], kinds: [], keep: [text] })) ?? [];

/** A timetabled trip with no live alert listed: where else to look. */
export function CheckAlerts({ plan }: { plan: TransitPlan }) {
  return plan.scheduled && alertsOf(plan).length === 0 ? <p className="hint transit-note">{t("Check service alerts before you go.")}</p> : null;
}

/** WMATA's own words, in English whatever the page's language. */
const ENGLISH = { lang: "en", dir: "auto" } as const;

export function TransitAlerts({ plan }: { plan: TransitPlan }) {
  const { live } = plan;
  const alerts = alertsOf(plan);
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
                <p {...ENGLISH}>{alert.text}</p>
                <p className="hint">{live.credit}</p>
              </details>
            ) : (
              <p>{head}</p>
            )}
            {alert.keep.map((sentence) => (
              <p key={sentence} className="alert-kept" {...ENGLISH}>
                {sentence}
              </p>
            ))}
          </li>
        );
      })}
    </ul>
  );
}
