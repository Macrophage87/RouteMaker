/**
 * Plan's wait for a route: a popup in the middle of the page with every step, the one under way marked, the seconds and
 * Cancel (the owner, 2027-01-01: "Move the steps to a big popup in the middle", "And put the earlier and later steps
 * there too"). The platform's modal <dialog>, on the page's body, so a phone's folded sheet does not hide it. Escape is
 * Cancel. The focus starts on the heading, so a second Enter does not cancel, and goes back where it was.
 */
import { useEffect, useId, useLayoutEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { planLanguageAttributes, t } from "../lib/i18n.ts";
import { planSteps, planStepSaid, stepsDone, type PlanStepState } from "../lib/planProgress.ts";
import type { PlanStep } from "../lib/api.ts";
import { useLongerThan } from "./hooks.ts";

export interface PlanRouting {
  /** The step the server says it is on; null where it has not said. */
  step: PlanStep | null;
  elapsed: string;
  /** Why no step is under way ("Busy; long trips wait their turn."); null otherwise. */
  note?: string | null;
}

/** A route that comes sooner opens no popup (our default, unmeasured). */
export const STEPS_AFTER_MS = 400;

const MARK: Record<PlanStepState, string> = { done: "✓", now: "●", later: "○" };

export function PlanSteps({ routing, onCancel }: { routing: PlanRouting | null; onCancel: () => void }) {
  const open = useLongerThan(routing !== null, STEPS_AFTER_MS);
  const opener = useRef<Element | null>(null);
  // Closed: the focus goes back, unless the page has put it elsewhere. Plan's Route may have gone for Save in its place.
  useEffect(() => {
    if (!open) return;
    return () => {
      if (document.activeElement && document.activeElement !== document.body) return;
      const back = opener.current; // eslint-disable-line react-hooks/exhaustive-deps -- as it is at the close
      const kept = back instanceof HTMLElement && back !== document.body && back.isConnected ? back : null;
      (kept ?? document.querySelector<HTMLElement>(".plan-map-bar .save-route-open") ?? document.querySelector<HTMLElement>(".plan-panel"))?.focus({ preventScroll: true });
    };
  }, [open]);
  return open && routing ? createPortal(<StepsDialog routing={routing} onCancel={onCancel} opener={opener} />, document.body) : null;
}

function StepsDialog({ routing, onCancel, opener }: { routing: PlanRouting; onCancel: () => void; opener: { current: Element | null } }) {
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
