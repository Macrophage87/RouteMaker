/**
 * A transit ride type's trip in the route panel (TRANSIT-ASSIST): the options, quickest first, as a
 * labelled list of buttons (riding the whole way is always one; the owner, 2026-10-12), then the
 * chosen one's scheduled total, the time of riding the whole way (said plainly when it is quicker),
 * the steps as a real ordered list named "Steps, in order" (ride, dock, walk, board, ride), the notes,
 * a legend that names each line on the map in words, and the source citations. Plain words, so a
 * screen reader hears the same plan the map draws, in the order it is ridden.
 */
import { Fragment, useId } from "react";
import type { StressSpan, TransitOption, TransitPlan, TransitStep } from "./lib/api.ts";
import { WALK_CASING, WALK_COLOUR, WALK_DASH, WALK_LINE_WIDTH } from "./lib/bikeshare.ts";
import type { PresetId } from "./lib/presets.ts";
import { PresetName } from "./lib/presetName.ts";
import { usableSpans } from "./lib/routeColours.ts";
import {
  OPTIONS_LABEL,
  RIDE_COLOUR,
  RIDE_LINE_WIDTH,
  STEPS_LABEL,
  TRANSIT_COLOUR,
  TRANSIT_DASH,
  TRANSIT_LINE_WIDTH,
  accessWords,
  atChange,
  drawOf,
  legWords,
  optionFigures,
  optionLegs,
  rideWord,
  stepIcon,
  stepStressSaid,
  tripNotes,
} from "./lib/transit.ts";
import { linesMark } from "./lib/transitMarks.ts";
import { formatDuration } from "./lib/format.ts";
import { placeLetter } from "./lib/letteredPlaces.ts";
import { TransitAlerts, TransitWarnings } from "./TransitAlerts.tsx";
import { Icon } from "./Icon.tsx";
import { DepartureTimer } from "./DepartureTimer.tsx";
import { RIDE_REST, RIDE_REST_HINT } from "./lib/rideTrip.ts";
import { t } from "./lib/i18n.ts";
import { walkTurnTexts } from "./lib/walkCues.ts";

function Swatch({ colour, dash, width }: { colour: string; dash?: [number, number]; width: number }) {
  return (
    <svg width="44" height="12" aria-hidden="true" focusable="false">
      <line x1="2" y1="6" x2="42" y2="6" stroke={WALK_CASING} strokeWidth={width + 3} strokeLinecap="round" />
      <line x1="2" y1="6" x2="42" y2="6" stroke={colour} strokeWidth={width} strokeLinecap="round" strokeDasharray={dash?.map((d) => d * width).join(" ")} />
    </svg>
  );
}

/**
 * A step's detail, closed until asked for (Stephen, 2026-11-02; the inverted pyramid): a transit step's stops after the
 * one boarded, the last one the stop to get off; a walk's turns, in the words Ride says them.
 */
function StepMore({ step }: { step: TransitStep }) {
  const stops = (step.stops ?? []).slice(1);
  const turns = walkTurnTexts(step.turns);
  if (stops.length > 0) {
    return (
      <details className="transit-step-more">
        <summary>{stops.length === 1 ? t("1 stop") : t("{n} stops", { n: stops.length })}</summary>
        <ol>
          {stops.map((stop, i) => (
            <li key={`${i}-${stop.name}`}>
              {/* Marked in words too, as stop by stop's card is: a screen reader does not say bold (the release review's N2). */}
              {i === stops.length - 1 ? (
                <>
                  <strong>{stop.name}</strong> · {t("get off")}
                </>
              ) : (
                stop.name
              )}
            </li>
          ))}
        </ol>
      </details>
    );
  }
  if (turns.length > 0) {
    return (
      <details className="transit-step-more">
        <summary>{turns.length === 1 ? t("1 turn") : t("{count} turns", { count: turns.length })}</summary>
        <ol>
          {turns.map((turn, i) => (
            <li key={`${i}-${turn}`}>{turn}</li>
          ))}
        </ol>
      </details>
    );
  }
  return null;
}

/** Facts on one line: a dot between them on the screen, a comma where they are read out. */
function Facts({ facts }: { facts: readonly string[] }) {
  return facts.map((fact, i) => (
    <Fragment key={fact}>
      {i > 0 && (
        <>
          <span aria-hidden="true"> · </span>
          <span className="visually-hidden">, </span>
        </>
      )}
      <bdi className="fact">{fact}</bdi>
    </Fragment>
  ));
}

/** One trip of the list, in Go and in Plan: its lines and its time, then the few figures that tell it from the others. */
function OptionWords({ option, index, rideM }: { option: TransitOption; index: number; rideM?: number | null }) {
  const legs = optionLegs(option);
  const figures = optionFigures(option, option.chosen ? rideM : null);
  return (
    <>
      <span aria-hidden="true">{placeLetter(index)}</span>
      <span className="visually-hidden">{`${placeLetter(index)}: `}</span>
      <span>
        {legs.length === 0
          ? option.label
          : legs.map((leg, i) => (
              <Fragment key={i}>
                {i > 0 && (
                  <>
                    <span aria-hidden="true"> → </span>
                    <span className="visually-hidden">, </span>
                  </>
                )}
                <span className="fact" aria-hidden="true">
                  {leg.shown}
                </span>
                <span className="visually-hidden">{leg.said}</span>
              </Fragment>
            ))}
      </span>
      <span className="visually-hidden">, </span>
      <strong>
        <bdi>{t("{min} min", { min: option.minutes })}</bdi>
      </strong>
      {figures.length > 0 && (
        <span className="option-line">
          <span className="visually-hidden">. </span>
          <Facts facts={figures} />
        </span>
      )}
      {option.parked_note && (
        <span className="option-line option-out">
          <span className="visually-hidden">. </span>
          {option.parked_note}
        </span>
      )}
      {option.elevator_out && (
        <span className="option-line option-out">
          <span className="visually-hidden">. </span>
          <Icon name="elevator-out" size={16} /> {t("Elevator out")}
        </span>
      )}
    </>
  );
}

/** Go's steps, a row each with its minutes: what the rows above leave out (the stations, the waits, the stops, the turns). */
function StepRows({ steps }: { steps: readonly TransitStep[] }) {
  return (
    <ol className="transit-steps step-rows" role="list" aria-label={t("Steps, waits and stops")}>
      {steps.map((step, index) => {
        const icon = <Icon name={stepIcon(steps, index)} />;
        const time = <bdi className="leg-time">{formatDuration(step.seconds)}</bdi>;
        if (drawOf(step) === "transit") {
          const line = linesMark(step.system, step.lines, step.mode, legWords()).spoken;
          return (
            <Fragment key={index}>
              {step.wait_s > 0 && (
                <li>
                  {icon}
                  <span>{t("Wait for the {line}", { line: line.replace(/^Bus /, "bus ") })}</span> <bdi className="leg-time">{formatDuration(step.wait_s)}</bdi>
                </li>
              )}
              <li>
                {step.wait_s > 0 ? <span /> : icon}
                <span>{line}</span> {time}
                {step.mode === "bus" && step.with_bike && <span className="hint leg-hint"> {t("Put your bike on the bus's front rack.")}</span>}
                <StepMore step={step} />
              </li>
            </Fragment>
          );
        }
        const words =
          step.mode === "enter" || step.mode === "exit"
            ? accessWords(steps, index)
            : step.mode === "take" && step.to
              ? t("Walk to {place}", { place: step.to })
              : drawOf(step) === "ride"
                ? rideWord()
                : t("Walk");
        return (
          <li key={index}>
            {icon}
            <span>{words}</span> {time}
            <StepMore step={step} />
          </li>
        );
      })}
    </ol>
  );
}

/** The map's lines, a row each. A ride's traffic stress has its colors in the bar above; one with none is a plain line. */
function MapKey({ steps }: { steps: readonly TransitStep[] }) {
  const plain = steps.some((step) => drawOf(step) === "ride" && !step.route_line && step.coordinates.length >= 2 && !usableSpans(step.stress_spans));
  return (
    <ul className="trip-key hint" role="list" aria-label={t("Map key")}>
      <li>
        <Swatch colour={TRANSIT_COLOUR} dash={TRANSIT_DASH} width={TRANSIT_LINE_WIDTH} /> {steps.some((step) => step.mode === "ferry") ? t("Train, bus or ferry") : t("Train or bus")}
      </li>
      <li>
        <Swatch colour={WALK_COLOUR} dash={WALK_DASH} width={WALK_LINE_WIDTH} /> {t("Walk")}
      </li>
      {plain && (
        <li>
          <Swatch colour={RIDE_COLOUR} width={RIDE_LINE_WIDTH} /> {t("Ride, traffic stress unknown")}
        </li>
      )}
    </ul>
  );
}

export function TransitSummary({
  plan,
  preset,
  onPick,
  busy = false,
  announce,
  onMissed,
  lineSpans,
  onRideRest,
  rideM,
  go = false,
}: {
  plan: TransitPlan;
  /** The route's own stress sections: its line is the first ride's, said in that step's words. */
  lineSpans?: readonly StressSpan[];
  /** The ride type, for the heading: its name (emoji kept from a screen reader) and the total. */
  preset: PresetId;
  /** Plan another option, by its key; absent, the options are listed but not pressable. */
  onPick?: (key: string) => void;
  /** A plan is on its way: the buttons wait. */
  busy?: boolean;
  /** The page's status line, for the departure's milestones and a miss. */
  announce?: (text: string) => void;
  /** The departure would be missed: plan again, for the next one. */
  onMissed?: () => void;
  /** The chosen trip's rides, routed, in metres: its row's figure, over the list's estimate. */
  rideM?: number | null;
  /** Ride the rest (lib/rideTrip.ts), where the trip has a riding leg after its transit. */
  onRideRest?: () => void;
  /**
   * Go's sheet (Stephen 2026-11-12, "Fold the steps shut in Go"): the warnings, the alerts and the trip's legs are above
   * (LegRows.tsx); here the other trips, then the full steps with the map's key, each behind its own fold.
   */
  go?: boolean;
}) {
  const id = useId();
  const notes = tripNotes(plan).steps;
  const options = plan.options.length > 1 && (
    <ol className="transit-options" aria-label={OPTIONS_LABEL}>
      {plan.options.map((option, index) => (
        <li key={option.key}>
          <button
            type="button"
            className={option.chosen ? "transit-option chosen" : "transit-option"}
            aria-pressed={option.chosen}
            aria-disabled={busy || !onPick || undefined}
            onClick={() => {
              if (!busy && onPick && !option.chosen) onPick(option.key);
            }}
          >
            <OptionWords option={option} index={index} rideM={rideM} />
          </button>
        </li>
      ))}
    </ol>
  );
  const steps = (
    <ol className="transit-steps" aria-label={STEPS_LABEL}>
      {plan.steps.map((step, index) => {
        // Each ride's traffic stress, in the route chart's words (every ride's, the first's too).
        const stress = stepStressSaid(step, lineSpans);
        return (
          <li key={index} className={`transit-step transit-${step.mode}`}>
            <Icon name={stepIcon(plan.steps, index)} size={16} />
            <span className="transit-step-text">{step.text}</span>
            {stress && <span className="transit-step-stress"> {stress}</span>}
            {step.live && <span className="transit-step-live"> {step.live.text}</span>}
            <StepMore step={step} />
          </li>
        );
      })}
    </ol>
  );
  const rideRest = onRideRest && (
    <div className="actions transit-rest">
      <button type="button" className="secondary" onClick={onRideRest} aria-describedby={`${id}-rest`}>
        {RIDE_REST}
      </button>
      <p id={`${id}-rest`} className="hint">
        {RIDE_REST_HINT}
      </p>
    </div>
  );
  const noteList = notes.map((note) => (
    <p key={note} className="hint transit-note">
      {note}
    </p>
  ));
  // A frequent service has no clock time: its wait is half the time between two of them (core/transit.py).
  const about = plan.scheduled && (
    <>
      <MapKey steps={plan.steps} />
      {plan.steps.some((step) => step.every_min && !step.departs) && <p className="hint transit-note">{t("Frequent service: average wait shown.")}</p>}
    </>
  );
  const head = (
    <h3 id={`${id}-heading`} className={go ? "visually-hidden" : undefined}>
      <PresetName id={preset} suffix={`: ${plan.summary.replace(/\.$/, "")}`} />
    </h3>
  );
  if (go) {
    return (
      <section className="transit transit-go" aria-labelledby={`${id}-heading`}>
        {head}
        {/* Only where riding the whole way is quicker: "Transit saves about 112 min" told a rider who chose transit what
            the time above already says (intuitiveness review, 2026-11-21). */}
        {plan.riding_quicker && !plan.direct && plan.bike_only_s !== null && <p>{t("Quicker to ride: {time}", { time: formatDuration(plan.bike_only_s) })}</p>}
        {options && (
          <details>
            <summary>
              {t("Trips")} <bdi className="fold-note">{t("{min} min", { min: plan.options.map((option) => option.minutes).join(" · ") })}</bdi>
            </summary>
            {options}
          </details>
        )}
        <details>
          <summary>{t("Steps, waits and stops")}</summary>
          <StepRows steps={plan.steps} />
          {noteList}
          {about}
        </details>
        {rideRest}
      </section>
    );
  }
  return (
    <section className="transit" aria-labelledby={`${id}-heading`}>
      {head}
      {options}
      <p className="transit-total">
        <strong>{plan.summary}</strong>
      </p>
      {plan.departure && <DepartureTimer departure={plan.departure} change={atChange(plan)} announce={announce} onMissed={onMissed} />}
      {/* Riding the whole way quicker is a plain line, not a warning box (P11): nothing is wrong. */}
      {plan.comparison && <p className={plan.riding_quicker ? "transit-compare" : "transit-compare hint"}>{plan.comparison}</p>}
      <TransitWarnings plan={plan} />
      <TransitAlerts plan={plan} />
      {steps}
      {rideRest}
      {noteList}
      {plan.scheduled && <p className="hint transit-note">{t("Check service alerts before you go.")}</p>}
      {about}
      {/* The trip's sources (its schedules and WMATA's live data) are in the route's Info, once (P10). */}
    </section>
  );
}
