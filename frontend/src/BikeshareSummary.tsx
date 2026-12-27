/**
 * The bikeshare plan in the route panel (FOLLOWUP-BIKESHARE): in Plan the steps in plain words and the
 * totals; in Go what its rows leave out; how fresh the counts are, an e-bike's choice of ending with the
 * operator's fee information, why the plan is as it is, and the source citation. Plain words and a real list, so a screen
 * reader hears the same plan the map draws; the walk legs have a legend that names their
 * dotted line.
 */
import { useId } from "react";
import type { BikeshareEnding, BikesharePlan } from "./lib/api.ts";
import type { Ending } from "./lib/dials.ts";
import {
  WALK_CASING,
  WALK_COLOUR,
  WALK_DASH,
  WALK_LINE_WIDTH,
  bikeshareNotes,
  endingChoices,
  endingLabel,
  hasEndingChoice,
  laterHeading,
  laterTripsNote,
  planHeading,
  totals,
} from "./lib/bikeshare.ts";
import { BikeshareNotes, Words } from "./BikeshareOptions.tsx";
import { formatDistance, formatDuration } from "./lib/format.ts";
import { t } from "./lib/i18n.ts";

export function BikeshareSummary({
  plan,
  ending: asked,
  onEnding,
  go = false,
}: {
  plan: BikesharePlan;
  /** The ending asked for, picked but perhaps not planned yet; the plan's own without one. */
  ending?: Ending;
  /** Plan this ending instead (an e-bike's choice). */
  onEnding: (ending: Ending) => void;
  /** Go's fold: what the trip's rows and options above do not say. Plan has no such rows, so it lists the steps and totals. */
  go?: boolean;
}) {
  const id = useId();
  const { offered, declined } = endingChoices(plan);
  // Go's options list holds both endings (one control per feature); a trip with stops has no list.
  const choice = hasEndingChoice(plan) && !(go && plan.options?.length);
  const { shown, detail } = bikeshareNotes(plan);
  // The dock's own words are the trip's steps, above.
  const hinted = (ending: BikeshareEnding) => ending.kind === "outside_dock" && !shown.includes(ending.text);
  const rows = go
    ? [
        { label: t("Bike"), value: plan.bike === "ebike" ? t("E-bike") : t("Classic") },
        { label: t("Walking"), value: formatDistance(plan.walk_m) },
        ...(plan.dock_s ? [{ label: t("At the docks"), value: formatDuration(plan.dock_s) }] : []),
      ]
    : totals(plan);
  // Older or missing counts are said with the notes.
  if (plan.availability === "live") rows.push({ label: t("Bike and dock counts"), value: t("Live, up to 1 min old") });
  const dash = WALK_DASH.map((d) => d * WALK_LINE_WIDTH).join(" ");
  return (
    <section className="bikeshare" aria-labelledby={`${id}-heading`}>
      <h3 id={`${id}-heading`} className={go ? "visually-hidden" : undefined}>
        {planHeading(plan)}
      </h3>
      {!go && (
        <>
          <ol className="bikeshare-steps">
            {plan.steps.map((step, index) => (
              <li key={index} className={`bikeshare-step bikeshare-${step.kind}`}>
                {step.text}
              </li>
            ))}
          </ol>
          <BikeshareNotes plan={plan} />
        </>
      )}
      {choice && (
        <fieldset className="bikeshare-endings">
          <legend>{t("Where the ride ends")}</legend>
          {offered.map((ending) => (
            <div key={ending.kind}>
              <label className="toggle">
                <input
                  type="radio"
                  name={`${id}-ending`}
                  checked={asked ? ending.kind === asked : ending.chosen}
                  onChange={() => onEnding(ending.kind)}
                  aria-describedby={!hinted(ending) ? undefined : `${id}-${ending.kind}`}
                />
                <span>{endingLabel(ending.kind)}</span>
              </label>
              {/* Beside the label, not in it: it can hold a link. */}
              {hinted(ending) && (
                <p id={`${id}-${ending.kind}`} className="hint">
                  <Words text={ending.text} />
                </p>
              )}
            </div>
          ))}
        </fieldset>
      )}
      {(plan.later ?? []).map((trip) => (
        <section key={trip.stop} className="bikeshare-later" aria-labelledby={`${id}-later-${trip.stop}`}>
          <h4 id={`${id}-later-${trip.stop}`}>{laterHeading(trip.stop)}</h4>
          <ol className="bikeshare-steps">
            {trip.steps.map((step, index) => (
              <li key={index} className={`bikeshare-step bikeshare-${step.kind}`}>
                {step.text}
              </li>
            ))}
          </ol>
        </section>
      ))}
      {((plan.later?.length ?? 0) > 0 || plan.later_note) && <p className="hint bikeshare-later-note">{laterTripsNote()}</p>}
      <dl className={go ? "bikeshare-facts" : "stats bikeshare-totals"}>
        {rows.map((row) => (
          <div key={row.label}>
            <dt>{row.label}</dt>
            <dd>
              <bdi>{row.value}</bdi>
            </dd>
          </div>
        ))}
      </dl>
      <ul className="trip-key hint" role="list" aria-label={t("Map key")}>
        <li>
          <svg width="44" height="12" aria-hidden="true" focusable="false">
            <line x1="2" y1="6" x2="42" y2="6" stroke={WALK_CASING} strokeWidth={WALK_LINE_WIDTH + 3} strokeLinecap="round" />
            <line
              x1="2"
              y1="6"
              x2="42"
              y2="6"
              stroke={WALK_COLOUR}
              strokeWidth={WALK_LINE_WIDTH}
              strokeLinecap="round"
              strokeDasharray={dash}
            />
          </svg> {t("Walk")}
        </li>
        <li>
          <span className="key-badge">1</span> {t("Take the bike")}
        </li>
        {plan.end.kind === "dock" && (
          <li>
            <span className="key-badge key-return">2</span> {t("Return the bike")}
          </li>
        )}
      </ul>
      {!choice && !go && <p className="hint bikeshare-ending">{offered[0]?.text}</p>}
      {declined.map((ending) => (
        <p key={ending.kind} className="hint bikeshare-ending-declined">
          <Words text={ending.reason_text ?? ""} />
        </p>
      ))}
      {plan.pricing_note && <p className="hint bikeshare-pricing">{plan.pricing_note}</p>}
      {detail.map((note) => (
        <p key={note} className="hint bikeshare-detail">
          <Words text={note} />
        </p>
      ))}
      <p className="route-credit bikeshare-credit">{plan.credit}</p>
    </section>
  );
}
