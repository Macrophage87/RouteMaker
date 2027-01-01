/** The popup PlanSteps.tsx opens while Plan works out a route, loaded on first use (later.tsx), with its styles. */
import { useId, useLayoutEffect, useRef } from "react";
import { planLanguageAttributes, t } from "../lib/i18n.ts";
import { planSteps, planStepSaid, stepsDone, type PlanStepState } from "../lib/planProgress.ts";
import type { PlanRouting } from "./PlanSteps.tsx";
import "./planSteps.css";

const MARK: Record<PlanStepState, string> = { done: "✓", now: "●", later: "○" };

export function StepsDialog({ routing, onCancel, opener }: { routing: PlanRouting; onCancel: () => void; opener: { current: Element | null } }) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const headingId = useId();
  useLayoutEffect(() => {
    if (!dialogRef.current?.contains(document.activeElement)) opener.current = document.activeElement;
    dialogRef.current?.showModal?.();
    headingRef.current?.focus();
  }, [opener]);
  const { step, elapsed, note } = routing;
  return (
    <dialog
      ref={dialogRef}
      className="ask-dialog plan-steps-dialog"
      aria-labelledby={headingId}
      {...planLanguageAttributes()}
      onCancel={(event) => {
        event.preventDefault();
        onCancel();
      }}
    >
      <div className="plan-steps-head">
        <h2 id={headingId} ref={headingRef} tabIndex={-1}>
          {t("Planning the route")}
        </h2>
        <span className="plan-elapsed">{elapsed}</span>
      </div>
      <progress className="planning" value={stepsDone(step)} aria-label={t("Planning route: {step}", { step: planStepSaid(step) })} />
      {note && <p className="plan-steps-note">{note}</p>}
      <ol className="plan-steps">
        {planSteps(step).map(({ words, state }) => (
          <li key={words} className={`plan-step-${state}`} aria-current={state === "now" ? "step" : undefined}>
            <span className="plan-step-mark" aria-hidden="true">
              {MARK[state]}
            </span>
            {words}
            {state === "done" && <span className="visually-hidden"> ({t("Done")})</span>}
          </li>
        ))}
      </ol>
      {/* The page's own live regions say nothing behind a modal. */}
      <p className="visually-hidden" role="status">
        {note ?? (step && planStepSaid(step))}
      </p>
      <button type="button" className="secondary plan-steps-cancel" onClick={onCancel}>
        {t("Cancel")}
      </button>
    </dialog>
  );
}
