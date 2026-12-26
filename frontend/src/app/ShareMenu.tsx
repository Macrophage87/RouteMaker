// One Share per route (the owner's call on the 2026-12-02 review, U1 and U3): Go had no way to send the route but
// Share live, and Plan offered sharing under five names in four places. Now one button, "Share", opens its choices
// in place: Go's are Send link and Share live; Plan's are Share route (it copies the link where there is no share
// sheet), Share ride, Share live, Share as image and Copy embed code, with how long the link is kept as a detail under them. A
// choice closes the list, puts the focus back on Share and does what it says; what it did is said under the
// button, outside the list, so it is heard however the list stands.
import { Fragment, useId, useRef, useState, type ReactNode } from "react";
import { t } from "../lib/i18n.ts";
import type { HoldHandlers } from "../lib/useHold.ts";
import { Icon } from "../Icon.tsx";
import { LinkBox } from "../LinkBox.tsx";
import { planScoped } from "../lib/planScope.ts";

/** The button's word, and the list's name. */
export const SHARE_MENU_LABEL = (): string => t("Share");
/** Go's choice for the route's link, through the phone's share sheet (else copied). */
export const SEND_LINK_LABEL = (): string => t("Send link");

export interface ShareChoice {
  key: string;
  label: string;
  onPress: () => void;
  /** What it does, said with it (and its tooltip). */
  about?: string;
  /** Held (or right-clicked): Share live's QR code (lib/broadcastQr.ts). */
  hold?: HoldHandlers;
  /** A short line shown under it (Plan's Share ride and Share live); its `about` is what is said. */
  hint?: string;
  /** It opens a dialog (Share as image). */
  dialog?: boolean;
}

export const ShareMenu = planScoped(function ShareMenu({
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
          // Only the list closes, not Go's sheet around it.
          event.stopPropagation();
          setOpen(false);
          openerRef.current?.focus();
        }
      }}
    >
      <button
        type="button"
        ref={openerRef}
        className="secondary share-menu-open"
        aria-expanded={choices.length > 1 ? open : undefined}
        aria-controls={choices.length > 1 ? listId : undefined}
        aria-describedby={describedBy}
        // One choice (Go's route that can't be ridden: Send link only) runs at once, with no list to pick from.
        onClick={() => (choices.length === 1 ? choices[0].onPress() : setOpen(!open))}
      >
        <Icon name="share" size={18} />
        {SHARE_MENU_LABEL()}
      </button>
      <div
        id={listId}
        className="share-menu-list"
        role="group"
        aria-label={SHARE_MENU_LABEL()}
        hidden={!open}
      >
        {choices.map((choice) => (
          <Fragment key={choice.key}>
            <button
              type="button"
              className={`secondary share-choice share-choice-${choice.key}`}
              title={choice.about}
              aria-describedby={
                choice.about ? `${listId}-${choice.key}` : undefined
              }
              aria-haspopup={choice.dialog ? "dialog" : undefined}
              {...choice.hold}
              onClick={() => {
                // The list closes with the focus back on Share (the button pressed is gone), then the choice runs.
                setOpen(false);
                openerRef.current?.focus();
                choice.onPress();
              }}
            >
              {choice.label}
            </button>
            {/* Shown only: a screen reader hears the fuller `about` with the button. */}
            {choice.hint && (
              <span className="hint share-choice-hint" aria-hidden="true">
                {choice.hint}
              </span>
            )}
          </Fragment>
        ))}
        {choices.map((choice) =>
          choice.about ? (
            <span
              key={choice.key}
              id={`${listId}-${choice.key}`}
              className="visually-hidden"
            >
              {choice.about}
            </span>
          ) : null,
        )}
        {choices.length > 1 && detail}
      </div>
      {/* One choice opens no list: its detail (Go's location line) stays in view beside Share. */}
      {choices.length === 1 && detail}
      <p id={`${listId}-said`} className="hint share-said" role="status">
        {said.text}
        {said.count % 2 === 1 ? " " : ""}
      </p>
      <LinkBox link={box} describedBy={`${listId}-said`} />
    </div>
  );
});
