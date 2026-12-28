/**
 * What a transit trip's rows (LegRows.tsx) leave out, in Go and in Plan alike (Stephen, 2026-12-27: "Simplicity should be
 * the default, unless people are intentionally going down the rabbit hole"), each behind its own fold: the other trips,
 * then every step (the stations, the waits, the stops, the turns) with the notes and the map's key.
 */
import { Fragment, useId } from "react";
import type { TransitOption, TransitPlan, TransitStep } from "./lib/api.ts";
import { WALK_CASING, WALK_COLOUR, WALK_DASH, WALK_LINE_WIDTH } from "./lib/bikeshare.ts";
import type { RideId } from "./lib/presets.ts";
import { PresetName } from "./lib/presetName.ts";
import { usableSpans } from "./lib/routeColours.ts";
import {
  OPTIONS_LABEL,
  RIDE_COLOUR,
  RIDE_LINE_WIDTH,
  TRANSIT_COLOUR,
  TRANSIT_DASH,
  TRANSIT_LINE_WIDTH,
  accessWords,
  drawOf,
  legWords,
  optionFigures,
  optionLegs,
  rideWord,
  stepIcon,
  tripNotes,
} from "./lib/transit.ts";
import { linesMark } from "./lib/transitMarks.ts";
import { formatDuration } from "./lib/format.ts";
import { placeLetter } from "./lib/letteredPlaces.ts";
import { Icon } from "./Icon.tsx";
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

/** One trip of the list: its lines and its time, then the few figures that tell it from the others. */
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

/** The steps, a row each with its minutes: what the rows above leave out (the stations, the waits, the stops, the turns). */
function StepRows({ steps }: { steps: readonly TransitStep[] }) {
  return (
    <ol className="transit-steps step-rows" role="list" aria-label={t("All steps")}>
      {steps.map((step, index) => {
        const icon = <Icon name={stepIcon(steps, index)} />;
        const time = <bdi className="leg-time">{formatDuration(step.seconds)}</bdi>;
        if (drawOf(step) === "transit") {
          const line = linesMark(step.system, step.line ? [step.line] : step.lines, step.mode, legWords()).spoken;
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
  onRideRest,
  rideM,
}: {
  plan: TransitPlan;
  /** The ride type, for the heading: its name (emoji kept from a screen reader) and the total. */
  preset: RideId;
  /** Plan another option, by its key; absent, the options are listed but not pressable. */
  onPick?: (key: string) => void;
  /** A plan is on its way: the buttons wait. */
  busy?: boolean;
  /** The chosen trip's rides, routed, in metres: its row's figure, over the list's estimate. */
  rideM?: number | null;
  /** Ride the rest (lib/rideTrip.ts), where the trip has a riding leg after its transit. */
  onRideRest?: () => void;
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
      {plan.steps.some((step) => step.every_min && !step.departs) && <p className="hint transit-note">{t("Waits are averages.")}</p>}
    </>
  );
  return (
    <section className="transit transit-go" aria-labelledby={`${id}-heading`}>
      <h3 id={`${id}-heading`} className="visually-hidden">
        <PresetName id={preset} suffix={`: ${plan.summary.replace(/\.$/, "")}`} />
      </h3>
      {options && (
        <details>
          <summary>
            {t("Trips")} <bdi className="fold-note">{t("{min} min", { min: plan.options.map((option) => option.minutes).join(" · ") })}</bdi>
          </summary>
          {options}
        </details>
      )}
      <details>
        <summary>{t("All steps")}</summary>
        <StepRows steps={plan.steps} />
        {noteList}
        {about}
      </details>
      {rideRest}
    </section>
  );
}
