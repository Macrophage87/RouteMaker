/**
 * Plan stays in English for the draft languages (lib/i18n.ts planStaysEnglish; the owner, 2026-10-28: "planning requires
 * nuances that can't be easily done by automatic translation"), while Go and Ride read in the rider's language. Some
 * components show in both (the Ride settings popup since 2026-11-21), so the phrase is chosen by where it renders, not
 * by the phrase: Plan's containers set PlanEnglish, and a component made with planScoped renders under it with t()
 * giving the English (inPlanEnglish), the words of the lib functions it calls included. Spanish Plan stays Spanish.
 */
import { createContext, useContext, type ReactNode } from "react";
import { inPlanEnglish } from "./i18n.ts";

/** True inside Plan's panel and map bar (App.tsx), false in Go. */
export const PlanEnglish = createContext(false);

/** A component that renders in Plan's English inside PlanEnglish, in the rider's language outside it. */
export function planScoped<P extends object>(render: (props: P) => ReactNode): (props: P) => ReactNode {
  function Scoped(props: P): ReactNode {
    const plan = useContext(PlanEnglish);
    return inPlanEnglish(plan, () => render(props));
  }
  Object.defineProperty(Scoped, "name", { value: render.name || "Scoped" });
  return Scoped;
}

/**
 * For words made in an event handler, after the render: the same choice planScoped makes, kept from the render
 * ("Keeping the route…" said from Plan's Save is English for the drafts, as the button it answers is).
 */
export function usePlanWords(): <T>(words: () => T) => T {
  const plan = useContext(PlanEnglish);
  return (words) => inPlanEnglish(plan, words);
}
