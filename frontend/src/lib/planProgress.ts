/**
 * Which step the planner is on while a route is planned (Stephen, 2026-12-29: "like which step it's on"), asked of the
 * server by the plan's id (core/plan_progress.py), with no guess at the time left: that depends on how busy the
 * planner is.
 */
import { useEffect, useState } from "react";
import { requestPlanStep, type PlanStep } from "./api.ts";
import { t } from "./i18n.ts";

/** Seconds apart, so inside the API's 60 a minute; a plan shorter than one wait is never asked about (our default). */
export const STEP_POLL_MS = 2_000;

const ORDER: readonly PlanStep[] = ["route", "compare", "calm", "crossings", "answer"];

const words = (step: PlanStep): string => {
  if (step === "route") return t("Finding a route");
  if (step === "compare") return t("Comparing other ways");
  if (step === "calm") return t("Looking for calmer streets");
  if (step === "crossings") return t("Looking for easier crossings");
  return t("Checking traffic stress");
};

/** "Step 3 of 5: Looking for calmer streets", or "Planning" where the server has not said. */
export function planStepSaid(step: PlanStep | null): string {
  if (step === null) return t("Planning");
  return t("Step {n} of {count}: {step}", { n: ORDER.indexOf(step) + 1, count: ORDER.length, step: words(step) });
}

export type PlanStepState = "done" | "now" | "later";

/** Every step in order, each done, under way or still to come; all to come where the server has not said. */
export function planSteps(step: PlanStep | null): { words: string; state: PlanStepState }[] {
  const now = step === null ? -1 : ORDER.indexOf(step);
  return ORDER.map((one, i) => ({ words: words(one), state: i < now ? "done" : i === now ? "now" : "later" }));
}

/** The share of the steps behind the plan, for the bar; undefined where the step is not known. */
export function stepsDone(step: PlanStep | null): number | undefined {
  return step === null ? undefined : ORDER.indexOf(step) / ORDER.length;
}

/** The step the plan `planId` is on (null: nothing planned, or not known), asked every STEP_POLL_MS while it runs. */
export function usePlanStep(planId: string | null, ask: (planId: string) => Promise<PlanStep | null> = requestPlanStep): PlanStep | null {
  const [at, setAt] = useState<{ planId: string; step: PlanStep } | null>(null);
  useEffect(() => {
    if (planId === null) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const next = () => {
      timer = setTimeout(async () => {
        const step = await ask(planId);
        if (!live) return;
        if (step) setAt({ planId, step });
        next();
      }, STEP_POLL_MS);
    };
    next();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [planId, ask]);
  return at && at.planId === planId ? at.step : null;
}
