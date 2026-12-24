// Plan's ride card on a phone (the owner, 2026-12-24: "Build it"): with a route drawn, the form that made it folds
// into one card under the route's numbers. The top row is the route's title and stops, and opens the points in place;
// the lower row holds how the ride ends, which opens in place, and the ride type and Ride settings, which open as they
// do everywhere else. The parts are the planner's own (Planner.tsx PointsSection, LoopWays, RideSection), never second
// copies. Before a route, and on a computer, it is only the box they sit in.
import { useLayoutEffect, useRef, type ReactNode } from "react";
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
  /** How the ride ends: its words now, and its choice (Planner.tsx LoopWays). Null where the title says it, or no choice. */
  ways: { label: string; said: boolean; choice: ReactNode } | null;
  ride: ReactNode;
}

/** The card's top row, where the focus goes from a point that is folded away (App.tsx). */
export const CARD_POINTS_ID = "ride-card-points";

export const RideCard = planScoped(function RideCard({ folds, title, open, onOpen, points, ways, ride }: RideCardProps) {
  const boxRef = useRef<HTMLDivElement>(null);
  const waysRef = useRef<HTMLButtonElement>(null);
  // Escape from a part: its own button, or the top row where the title now says how the ride ends.
  const back = useRef<CardPart | null>(null);
  useLayoutEffect(() => {
    if (!folds) return;
    if (back.current) ((back.current === "ways" && waysRef.current) || document.getElementById(CARD_POINTS_ID))?.focus({ preventScroll: true });
    back.current = null;
    // As much of the opened part as fits, its own row never pushed off the top.
    if (open) boxRef.current?.scrollIntoView?.({ block: "nearest", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }, [open, folds]);
  const showWays = folds && ways && open !== "points" && (!ways.said || open === "ways");
  const words = folds ? title() : null;
  const toggle = (part: CardPart) => ({
    type: "button" as const,
    "aria-expanded": open === part,
    onClick: () => onOpen(open === part ? null : part),
  });
  return (
    <div
      ref={boxRef}
      className={folds ? "ride-card" : "ride-form"}
      onKeyDown={(event) => {
        if (event.key !== "Escape" || event.defaultPrevented || !folds || !open || (event.target as Element).closest("dialog")) return;
        event.preventDefault();
        back.current = open;
        onOpen(null);
      }}
    >
      {words && (
        <h2 className="ride-card-title">
          <button {...toggle("points")} className="ride-card-part" id={CARD_POINTS_ID} aria-controls="points-body">
            <span>
              {words.title} <span className="ride-card-middle">{words.middle}</span>
            </span>
          </button>
        </h2>
      )}
      {points}
      <div className={folds ? "ride-card-parts" : "ride-form"}>
        {showWays && (
          <button {...toggle("ways")} ref={waysRef} className="ride-card-part" aria-controls="ride-card-ways">
            <span>
              <span className="visually-hidden">{t("How the ride ends")}: </span>
              {ways.label}
            </span>
          </button>
        )}
        {ride}
      </div>
      {showWays && (
        <div id="ride-card-ways" hidden={open !== "ways"}>
          {open === "ways" && ways.choice}
        </div>
      )}
    </div>
  );
});
