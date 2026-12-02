// One Share per route (the owner's call on the 2026-12-02 review, U1 and U3): Go had no way to send the route but
// Share live, and Plan offered sharing under five names in four places. Now one button, "Share", opens its choices in
// place: Go's are Send link and Share live; Plan's are Copy link, Share route, Share ride, Share live and Share as
// image, with how long the link is kept as a detail under them. A choice closes the list and does what it says; what
// it did is said under the button, outside the list, so it is heard however the list stands.
import { useId, useRef, useState, type ReactNode } from "react";
import { t } from "../lib/i18n.ts";
import type { HoldHandlers } from "../lib/useHold.ts";
import { Icon } from "../Icon.tsx";
import { LinkBox } from "../LinkBox.tsx";

/** The button's word, and the list's name. */
export const SHARE_MENU_LABEL = t("Share");
/** Go's choice for the route's link, through the phone's share sheet (else copied). */
export const SEND_LINK_LABEL = t("Send link");

export interface ShareChoice {
  key: string;
  label: string;
  onPress: () => void;
  /** What it does, said with it (and its tooltip). */
  about?: string;
  /** Held (or right-clicked): Share live's QR code (lib/broadcastQr.ts). */
  hold?: HoldHandlers;
  /** It opens a dialog (Share as image). */
  dialog?: boolean;
  /** An element on the page that describes it too (the location line, OWNER-DECISIONS 395). */
  describedBy?: string;
}

export function ShareMenu({
  choices,
  detail = null,
  className = "",
  said = { text: "", count: 0 },
  box = "",
  describedBy,
}: {
  choices: readonly ShareChoice[];
  /** Under the choices: how long the link is kept, and the location line (Plan). */
  detail?: ReactNode;
  className?: string;
  /** What the last choice did (a copy, a failure, a line not kept), said politely. */
  said?: { text: string; count: number };
  /** The link a choice could neither share nor copy, shown to copy by hand; "" with none. */
  box?: string;
  /** The location line's id (OWNER-DECISIONS 395): it describes Share, so it is read before the sheet opens. */
  describedBy?: string;
}) {
  const [open, setOpen] = useState(false);
  const listId = useId();
  const openerRef = useRef<HTMLButtonElement>(null);
  return (
    <div
      className={`share-menu ${className}`.trim()}
      onKeyDown={(event) => {
        if (event.key === "Escape" && open) {
          event.preventDefault();
          setOpen(false);
          openerRef.current?.focus();
        }
      }}
    >
      <button type="button" ref={openerRef} className="secondary share-menu-open" aria-expanded={open} aria-controls={listId} aria-describedby={describedBy} onClick={() => setOpen(!open)}>
        <Icon name="link" size={18} />
        {SHARE_MENU_LABEL}
      </button>
      <div id={listId} className="share-menu-list" role="group" aria-label={SHARE_MENU_LABEL} hidden={!open}>
        {choices.map((choice) => (
          <button
            key={choice.key}
            type="button"
            className={`secondary share-choice share-choice-${choice.key}`}
            title={choice.about}
            aria-describedby={[choice.about ? `${listId}-${choice.key}` : "", choice.describedBy ?? ""].join(" ").trim() || undefined}
            aria-haspopup={choice.dialog ? "dialog" : undefined}
            {...choice.hold}
            onClick={() => {
              setOpen(false);
              choice.onPress();
            }}
          >
            {choice.label}
          </button>
        ))}
        {choices.map((choice) =>
          choice.about ? (
            <span key={choice.key} id={`${listId}-${choice.key}`} className="visually-hidden">
              {choice.about}
            </span>
          ) : null,
        )}
        {detail}
      </div>
      <p id={`${listId}-said`} className="hint share-said" role="status">
        {said.text}
        {said.count % 2 === 1 ? " " : ""}
      </p>
      <LinkBox link={box} describedBy={`${listId}-said`} />
    </div>
  );
}
