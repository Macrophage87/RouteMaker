// Plan's ride card on a phone (the owner, 2026-12-24: "Build it"): with a route drawn, the form that made it folds
// into one card under the route's numbers. The top row is the route's title and stops, and opens the points in place;
// the lower row holds how the ride ends, which opens under it, and the ride type and Ride settings, which open as they
// do everywhere else. The parts are the planner's own (Planner.tsx PointsSection, LoopWays, RideSection), never second
// copies. Before a route, and on a computer, it is only the box they sit in.
import { useLayoutEffect, useRef, type FormEvent, type ReactNode } from "react";
import { t } from "../lib/i18n.ts";
import type { CardPart, CardTitle } from "../lib/rideCard.ts";
import { planScoped } from "../lib/planScope.ts";

export interface RideCardProps {
  /** A phone with a route drawn: the parts fold. False: everything shows as it is. */
  folds: boolean;
  /** Its words, made here so they are in Plan's language (lib/planScope.ts). */
  title: () => CardTitle;
  open: CardPart | null;
  onOpen: (part: CardPart | null) => void;
  /** Points on their own rows, and what must show with them folded (the notice, federal land): Planner.tsx PointsSection. */
  points: ReactNode;
  /** How the ride ends: its words now, and its choice (Planner.tsx LoopWays). Null with no choice (Mass Ride). */
  ways: { label: string; choice: ReactNode } | null;
  ride: ReactNode;
  /** Under them, folded or not: what this one trip adds (FerryCheck.tsx). */
  below?: ReactNode;
  /** Something typed in it: App keeps the points open for a rider typing as the first route arrives. */
  onInput: (event: FormEvent<HTMLElement>) => void;
}

/** The card's top row, where the focus goes from a point that is folded away (App.tsx). */
export const CARD_POINTS_ID = "ride-card-points";

export const RideCard = planScoped(function RideCard({ folds, title, open, onOpen, points, ways, ride, below, onInput }: RideCardProps) {
  const boxRef = useRef<HTMLDivElement>(null);
  const waysRef = useRef<HTMLButtonElement>(null);
  const folded = useRef(false);
  useLayoutEffect(() => {
    // As much of the opened part as fits, its own row never pushed off the top. Not as the card first folds: points
    // open then are being typed in, and stay where they are (App.tsx).
    if (open && folded.current) boxRef.current?.scrollIntoView?.({ block: "nearest", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    folded.current = folds;
  }, [open, folds]);
  const words = folds ? title() : null;
  const toggle = (part: CardPart) => ({
    type: "button" as const,
    className: "ride-card-part",
    "aria-expanded": open === part,
    onClick: () => onOpen(open === part ? null : part),
  });
  return (
    <div
      ref={boxRef}
      className={folds ? "ride-card" : "ride-form"}
      onInput={onInput}
      onKeyDown={(event) => {
        if (event.key !== "Escape" || event.defaultPrevented || !folds || !open || (event.target as Element).closest("dialog")) return;
        event.preventDefault();
        (open === "ways" ? waysRef.current : document.getElementById(CARD_POINTS_ID))?.focus();
        onOpen(null);
      }}
    >
      {words && (
        <h2 className="ride-card-title">
          <button {...toggle("points")} id={CARD_POINTS_ID} aria-controls="points-body">
            <span>
              {words.title} <span className="ride-card-middle">{words.middle}</span>
            </span>
          </button>
        </h2>
      )}
      {points}
      <div className={folds ? "ride-card-parts" : "ride-form"}>
        {folds && ways && (
          <>
            <button {...toggle("ways")} ref={waysRef} aria-controls="ride-card-ways">
              <span>
                <span className="visually-hidden">{t("How the ride ends")}: </span>
                {ways.label}
              </span>
            </button>
            {/* Next after its button; shown under the whole row (styles.css). */}
            <div id="ride-card-ways" hidden={open !== "ways"}>
              {open === "ways" && ways.choice}
            </div>
          </>
        )}
        {ride}
      </div>
      {below}
    </div>
  );
});
