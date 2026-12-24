/**
 * "Same ride or a new one?" (2026-11-05): asked once when the organiser copies or shares a Group or Mass Ride plan's
 * link, or starts its ride, and the plan's link went out more than 12 hours ago (lib/rideGroup.ts asksSameRide), or the
 * plan was changed after its link went out (`lead`: SAME_RIDE_EDITED_LEAD; the owner, 2026-11-06). Same
 * ride keeps the link's key; New ride makes a new ride id and key, then goes on. The platform's modal <dialog>: Same
 * ride comes first and takes the focus (v0.22.0, release review: Enter or a habitual tap must not cut off those with
 * the earlier link), and Escape goes back with nothing sent or started; a browser without it shows it in the page.
 */
import { useEffect, useId, useRef } from "react";
import { NEW_RIDE, SAME_RIDE, SAME_RIDE_CHOICES, SAME_RIDE_LEAD, SAME_RIDE_QUESTION } from "./lib/rideGroup.ts";

export function SameRideDialog({ open, onSame, onNew, onCancel, lead = SAME_RIDE_LEAD }: { open: boolean; onSame: () => void; onNew: () => void; onCancel: () => void; lead?: string }) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const sameRef = useRef<HTMLButtonElement>(null);
  const opener = useRef<Element | null>(null);
  const headingId = useId();
  const leadId = useId();
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    // Read from the attribute: a browser without the modal dialog has no `open` property either.
    const shown = dialog.hasAttribute("open");
    if (open && !shown) {
      opener.current = document.activeElement;
      // A browser without the modal dialog shows it open in the page, and Escape is read below.
      if (typeof dialog.showModal === "function") dialog.showModal();
      else dialog.setAttribute("open", "");
      sameRef.current?.focus();
    } else if (!open && shown) {
      if (typeof dialog.close === "function") dialog.close();
      else dialog.removeAttribute("open");
      if (opener.current instanceof HTMLElement && opener.current.isConnected) opener.current.focus();
    }
  }, [open]);
  return (
    <dialog
      ref={dialogRef}
      className="ask-dialog same-ride-dialog"
      aria-labelledby={headingId}
      aria-describedby={leadId}
      onCancel={(event) => {
        event.preventDefault();
        onCancel();
      }}
      onKeyDown={(event) => {
        // Where there is no modal dialog there is no cancel event: Escape goes back here.
        if (event.key === "Escape" && typeof dialogRef.current?.showModal !== "function") {
          event.preventDefault();
          onCancel();
        }
      }}
    >
      {open && (
        <>
          <h2 id={headingId}>{SAME_RIDE_QUESTION}</h2>
          <div id={leadId}>
            <p>{lead}</p>
            <ul className="setting-info-list">
              {SAME_RIDE_CHOICES.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </div>
          <div className="closure-choices">
            <button type="button" ref={sameRef} className="primary" onClick={onSame}>
              {SAME_RIDE}
            </button>
            <button type="button" className="secondary" onClick={onNew}>
              {NEW_RIDE}
            </button>
          </div>
        </>
      )}
    </dialog>
  );
}
