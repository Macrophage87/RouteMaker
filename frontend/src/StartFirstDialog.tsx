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
import { START_ASK_JOIN, START_ASK_START, startAsk, type AboardKind } from "./lib/navigate.ts";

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
