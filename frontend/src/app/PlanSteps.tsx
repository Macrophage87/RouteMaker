/**
 * Plan's wait for a route: a popup in the middle of the page with every step, the one under way marked, the seconds and
 * Cancel (the owner, 2027-01-01: "Move the steps to a big popup in the middle", "And put the earlier and later steps
 * there too"). The platform's modal <dialog>, on the page's body, so a phone's folded sheet does not hide it. Escape is
 * Cancel. The focus starts on the heading, so a second Enter does not cancel, and goes back where it was.
 */
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { typesText } from "../lib/editHistory.ts";
import type { PlanStep } from "../lib/api.ts";
import { useLongerThan } from "./hooks.ts";
import { later } from "./later.tsx";

export const StepsDialog = later(() => import("./PlanStepsDialog.tsx").then((m) => m.StepsDialog));

export interface PlanRouting {
  /** The step the server says it is on; null where it has not said. */
  step: PlanStep | null;
  elapsed: string;
  /** Said where no step is known ("Busy; long trips wait their turn.", "Still planning."); null otherwise. */
  note?: string | null;
}

/** A route that comes sooner opens no popup (our default, unmeasured). */
export const STEPS_AFTER_MS = 400;

const typing = (at: Element | null) => typesText(at as HTMLInputElement | null) && !!(at as HTMLInputElement).value;

export function PlanSteps({ routing, onCancel }: { routing: PlanRouting | null; onCancel: () => void }) {
  const due = useLongerThan(routing !== null, STEPS_AFTER_MS);
  const [open, setOpen] = useState(false);
  // Never over another question (a ride left going, a stop's name): it waits for that to close, looked at on each render,
  // which the seconds make twice a second. Nor over a box being typed in, as a link's first route is planned.
  useEffect(() => {
    if (!due) setOpen(false);
    else if (!open && !document.querySelector("dialog:modal") && !typing(document.activeElement)) setOpen(true);
  });
  const opener = useRef<Element | null>(null);
  // Closed: the focus goes back, unless the page has put it elsewhere. Folded away by the new route, it goes to the
  // route's heading; gone (Plan's Route, for Save in its place), to Save.
  const shown = due && open;
  useEffect(() => {
    if (!shown) return;
    return () => {
      if (document.activeElement && document.activeElement !== document.body) return;
      const back = opener.current; // eslint-disable-line react-hooks/exhaustive-deps -- as it is at the close
      const there = back instanceof HTMLElement && back !== document.body && back.isConnected;
      const next = there ? [back, document.getElementById("route-heading")] : [document.querySelector<HTMLElement>(".plan-map-bar .save-route-open")];
      for (const to of [...next, document.querySelector<HTMLElement>(".plan-panel")]) {
        to?.focus({ preventScroll: true });
        if (to && document.activeElement === to) return;
      }
    };
  }, [shown]);
  return shown && routing ? createPortal(<StepsDialog routing={routing} onCancel={onCancel} opener={opener} />, document.body) : null;
}
