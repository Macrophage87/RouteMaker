/**
 * A stop's name (Stephen 2026-10-24: a new stop "should also ask for a name"): the platform's modal <dialog>, as
 * Start ride on a computer's is. Asked as a stop is added (a Ctrl+click, or the road panel's Add as stop after a long
 * press) and from a stop's point menu (Edit stop). The name is optional: Add stop with the box empty
 * adds the stop unnamed, and the map's name for the spot is shown, as before. Enter is the main button; Escape is
 * Cancel, which adds nothing; on close the focus goes back where it was. A stop can have an icon on the map too
 * (Stephen 2026-11-10: "Stops can have icons too"), the notes' set; none is the first choice and the default.
 *
 * And details (Stephen 2026-12-13: "if you go to the grocery store give the shopping list", "Or for intervals, the
 * prescription"): a box of several lines under the icons, optional, shown on the stop's card in Ride. Enter there is a
 * new line, not the main button. A stop with none has "+ Details" in its place, which shows the box (the 2026-12-13
 * review: most stops have none, so the box is not on every Add stop); a stop with details opens with it shown. Details too long for the route's link (DETAILS_LINK_MAX) keep the dialog open, said.
 */
import { useEffect, useId, useRef, useState } from "react";
import { IconChoices } from "./NoteDialog.tsx";
import type { NoteIcon } from "./lib/routeNotes.ts";
import { STOP_DETAILS_HINT, STOP_DETAILS_LABEL, STOP_DETAILS_MAX, STOP_DETAILS_MORE, STOP_EDIT, STOP_NAME_ADD, STOP_NAME_CANCEL, STOP_NAME_HEADING, STOP_NAME_LABEL, STOP_NAME_MAX, STOP_NAME_SAVE } from "./lib/pointKinds.ts";

export interface StopNameAsk {
  /** "add": the stop is added on the main button; "rename": an existing stop's name changes. */
  mode: "add" | "rename";
  /** The name it has now (rename), or a place name to start from; empty for none. */
  name: string;
  /** Its icon now (rename); none for a new stop. */
  icon?: NoteIcon;
  /** Its details now (rename); none for a new stop. */
  details?: string;
}

export function StopNameDialog({
  ask,
  onDone,
  onCancel,
}: {
  ask: StopNameAsk | null;
  /** Done: null, or why the dialog stays open (details too long for the link). */
  onDone: (name: string, icon: NoteIcon | undefined, details: string) => string | null | void;
  onCancel: () => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const opener = useRef<Element | null>(null);
  const headingId = useId();
  const inputId = useId();
  const detailsId = useId();
  const hintId = useId();
  const errorId = useId();
  const [name, setName] = useState("");
  const [details, setDetails] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [icon, setIcon] = useState<NoteIcon | undefined>(undefined);
  const [detailsShown, setDetailsShown] = useState(false);
  const detailsRef = useRef<HTMLTextAreaElement>(null);
  const showDetails = useRef(false);
  const open = ask !== null;
  useEffect(() => {
    if (!detailsShown || !showDetails.current) return;
    showDetails.current = false;
    detailsRef.current?.focus();
  }, [detailsShown]);
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      opener.current = document.activeElement;
      setName(ask?.name ?? "");
      setIcon(ask?.icon);
      setDetails(ask?.details ?? "");
      setDetailsShown(!!ask?.details);
      setError(null);
      dialog.showModal?.();
      inputRef.current?.focus();
    } else if (!open && dialog.open) {
      dialog.close();
      if (opener.current instanceof HTMLElement && opener.current.isConnected) opener.current.focus();
    }
  }, [open, ask]);
  return (
    <dialog
      ref={dialogRef}
      className="ask-dialog stop-name-dialog"
      aria-labelledby={headingId}
      onCancel={(event) => {
        event.preventDefault();
        onCancel();
      }}
    >
      {ask && (
        <form
          method="dialog"
          onSubmit={(event) => {
            event.preventDefault();
            setError(onDone(name, icon, details) || null);
          }}
        >
          <h2 id={headingId}>{ask?.mode === "rename" ? STOP_EDIT : STOP_NAME_HEADING}</h2>
          <label htmlFor={inputId}>{STOP_NAME_LABEL}</label>
          <input
            id={inputId}
            ref={inputRef}
            type="text"
            value={name}
            maxLength={STOP_NAME_MAX}
            autoComplete="off"
            enterKeyHint="done"
            onChange={(event) => setName(event.target.value)}
          />
          <IconChoices name="stop-icon" icon={icon} onIcon={setIcon} none />
          {detailsShown ? (
            <>
              <label htmlFor={detailsId}>{STOP_DETAILS_LABEL}</label>
              <textarea
                id={detailsId}
                ref={detailsRef}
                className="stop-details-box"
                value={details}
                rows={4}
                maxLength={STOP_DETAILS_MAX}
                dir="auto"
                aria-describedby={error ? `${errorId} ${hintId}` : hintId}
                aria-invalid={error ? true : undefined}
                onChange={(event) => {
                  setDetails(event.target.value);
                  setError(null);
                }}
              />
            </>
          ) : (
            <button
              type="button"
              className="link stop-details-more"
              onClick={() => {
                showDetails.current = true;
                setDetailsShown(true);
              }}
            >
              {STOP_DETAILS_MORE}
            </button>
          )}
          <p id={errorId} className="note-error" role="alert">
            {error ?? ""}
          </p>
          {detailsShown && (
            <p id={hintId} className="hint">
              {STOP_DETAILS_HINT}
            </p>
          )}
          <div className="closure-choices">
            <button type="submit" className="primary">
              {ask.mode === "add" ? STOP_NAME_ADD : STOP_NAME_SAVE}
            </button>
            <button type="button" className="secondary" onClick={onCancel}>
              {STOP_NAME_CANCEL}
            </button>
          </div>
        </form>
      )}
    </dialog>
  );
}
