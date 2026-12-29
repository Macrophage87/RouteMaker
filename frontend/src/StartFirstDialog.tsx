/**
 * A ride started away from its start and off its line (lib/navigate.ts startsAway; Stephen, 2026-11-06: "If someone is
 * off route, they should be given the option of going to the start or to reroute from there"): asked once, at the
 * ride's first fix. Go to the start makes the start stop 1 (RideMode rideToStart); Join from here rides on as any ride
 * off its line does, re-planned from here to the route; where they may be on the trip's first bus or train (`aboard`),
 * one answer more says so, and it is followed from here (RideMode alreadyAboard). A trip that begins with a walk to a dock or
 * a stop has no start to ride to (`start` false): only whether they are aboard is asked, I'm on the bus or No, and No and
 * Escape go on as planned. The platform's modal <dialog>, as Already done? is: Go to the
 * start takes the focus and Escape is Go to the start. Left unanswered while the rider rides on (RESTART_AUTO_M, longer where they may be on board, but
 * till they are near the start or that first stop), RideMode closes it for them.
 */
import { useEffect, useId, useRef } from "react";
import { t } from "./lib/i18n.ts";

/** Said when a ride starts away from its start: the way there comes first. */
export const START_FIRST_SAID = t("Not near the start: going there first.");
/** Back within START_NEAR_M of the start on the way there (any entrance of a big place): the planned route from here. */
export const START_REACHED_SAID = t("You are at the start of the ride.");
/**
 * The question asked then (Stephen, 2026-11-06: "they should be given the option of going to the start or to reroute
 * from there, such as if they are already on the route"): StartFirstDialog's words, said as it opens.
 */
const START_ASK_HEADING = t("Not near the start");
const START_ASK_LEAD = t("Go to the start first, or join the route from here?");
const START_ASK_START = t("Go to the start");
const START_ASK_JOIN = t("Join from here");
/** ...and where they are on the way of the trip's first train or bus, past its first stop (onBoardStep.ts maybeAboard). */
export type AboardKind = "bus" | "train" | "ferry";
const ABOARD_ASK: Record<AboardKind, string> = { bus: t("Are you on the bus?"), train: t("Are you on the train?"), ferry: t("Are you on the ferry?") };
/** The question's title and words. With no start to ride to (`start` false), only whether they are aboard is asked. */
export function startAsk(aboard: AboardKind | null, start: boolean): { heading: string; lead: string } {
  const board = aboard ? ABOARD_ASK[aboard] : "";
  return start || !board ? { heading: START_ASK_HEADING, lead: board ? `${START_ASK_LEAD} ${board}` : START_ASK_LEAD } : { heading: board, lead: "" };
}

const ABOARD: Record<AboardKind, string> = { bus: t("I'm on the bus"), train: t("I'm on the train"), ferry: t("I'm on the ferry") };

export function StartFirstDialog({ open, aboard = null, start = true, onChoose }: { open: boolean; aboard?: AboardKind | null; start?: boolean; onChoose: (answer: "start" | "join" | "aboard") => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const firstRef = useRef<HTMLButtonElement>(null);
  const opener = useRef<Element | null>(null);
  const headingId = useId();
  const leadId = useId();
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      opener.current = document.activeElement;
      dialog.showModal?.();
      firstRef.current?.focus();
    } else if (!open && dialog.open) {
      dialog.close();
      if (opener.current instanceof HTMLElement && opener.current.isConnected) opener.current.focus();
    }
  }, [open]);
  const { heading, lead } = startAsk(aboard, start);
  return (
    <dialog
      ref={dialogRef}
      className="ask-dialog start-first-dialog"
      aria-labelledby={headingId}
      aria-describedby={lead ? leadId : undefined}
      onCancel={(event) => {
        event.preventDefault();
        onChoose(start ? "start" : "join");
      }}
    >
      {open && (
        <>
          <h2 id={headingId}>{heading}</h2>
          {lead && <p id={leadId}>{lead}</p>}
          <div className="closure-choices">
            {start && (
              <button type="button" ref={firstRef} className="primary" onClick={() => onChoose("start")}>
                {START_ASK_START}
              </button>
            )}
            {aboard && (
              <button type="button" ref={start ? undefined : firstRef} className={start ? "secondary" : "primary"} onClick={() => onChoose("aboard")}>
                {ABOARD[aboard]}
              </button>
            )}
            <button type="button" className="secondary" onClick={() => onChoose("join")}>
              {start ? START_ASK_JOIN : t("No")}
            </button>
          </div>
        </>
      )}
    </dialog>
  );
}
