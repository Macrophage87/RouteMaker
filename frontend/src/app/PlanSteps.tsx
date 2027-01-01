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
/** Its code is asked for again this long after it failed to arrive (our default, unmeasured). */
const RETRY_MS = 5_000;

/** A box with words in it, or one the rider has gone to (`was`: where the focus was as planning began) or cleared since. */
const typing = (at: Element | null, was: Element | null, typed: EventTarget | null) =>
  typesText(at as HTMLInputElement | null) && (!!(at as HTMLInputElement).value || at !== was || at === typed);

export function PlanSteps({ routing, onCancel }: { routing: PlanRouting | null; onCancel: () => void }) {
  const due = useLongerThan(routing !== null, STEPS_AFTER_MS);
  const [open, setOpen] = useState(false);
  // Its code is in before it opens: one that came later would open over a box gone to meanwhile.
  const [ready, setReady] = useState(StepsDialog.loaded);
  useEffect(() => {
    if (!due || ready) return;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let live = true;
    const load = () =>
      void StepsDialog.load().then(
        () => live && setReady(true),
        () => live && (retry = setTimeout(load, RETRY_MS)),
      );
    load();
    return () => {
      live = false;
      clearTimeout(retry);
    };
  }, [due, ready]);
  const was = useRef<Element | null>(null);
  const typed = useRef<EventTarget | null>(null);
  const planning = routing !== null;
  useEffect(() => {
    if (!planning) return;
    was.current = document.activeElement;
    typed.current = null;
    const note = (event: Event) => void (typed.current = event.target);
    document.addEventListener("input", note);
    return () => document.removeEventListener("input", note);
  }, [planning]);
  // Never over another question (a ride left going, a stop's name): it waits for that to close, looked at on each render,
  // which the seconds make twice a second. Nor over a box being typed in or just gone to, as a link's first route is planned.
  useEffect(() => {
    if (!due) setOpen(false);
    else if (!open && ready && !document.querySelector("dialog:modal") && !typing(document.activeElement, was.current, typed.current)) setOpen(true);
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
