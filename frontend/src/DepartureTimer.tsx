/**
 * An infrequent departure in the trip's panel (lib/departure.ts): the departure in words, always, and
 * when cutting it close a countdown to it with the time to spare. The countdown is plain text that
 * changes each second, not a live region, so a screen reader is never talked over; the milestones
 * (10, 5 and 2 minutes) and a miss are said through `announce`, the page's one status line. A miss
 * asks for a new plan (`onMissed`), which takes the next departure. No animation: the numbers change.
 *
 * On the ride screen (`riding`) the time to the departure decides, not the plan's spare time, which the way there has
 * used up: only its milestones are said, then that it may have left, with the one after. Nothing is planned again there.
 */
import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import type { TransitDeparture } from "./lib/api.ts";
import { countdown, departureAheadText, departureText, mapLabel, mayHaveLeftText, milestone, milestoneSaid, missedSaid, mmss, nextAfterText, vehicleName } from "./lib/departure.ts";
import { t } from "./lib/i18n.ts";

/** A translated sentence with its {places} filled by elements, so a language puts the countdown where its grammar wants it. */
function withPlaces(sentence: string, places: Readonly<Record<string, ReactNode>>): ReactNode[] {
  return sentence.split(/\{(\w+)\}/).map((part, i) => <Fragment key={i}>{i % 2 === 1 ? (part in places ? places[part] : `{${part}}`) : part}</Fragment>);
}

export function DepartureTimer({
  departure,
  announce,
  onMissed,
  compact = false,
  riding = false,
  waiting = true,
  noticeOnly = false,
  change = false,
  now = () => Date.now(),
}: {
  departure: TransitDeparture;
  announce?: (text: string) => void;
  onMissed?: () => void;
  /** Go's sheet at its smallest: one line, the map label's words, the same milestones and miss. */
  compact?: boolean;
  /** On the ride screen: judged by the time to the departure. */
  riding?: boolean;
  /** A recent fix still has the rider there: without one (underground) they may be on it, so it is not said to have left. */
  waiting?: boolean;
  /** The departure is shown beside it: here only that it is close or missed. Riding, the boarding card has that too, and its milestones alone are said. */
  noticeOnly?: boolean;
  /** A change on the way, not the first train or bus: leaving sooner is not all it takes. */
  change?: boolean;
  now?: () => number;
}) {
  const [at, setAt] = useState(now);
  const last = useRef<number | null>(null);
  const missedOnce = useRef(false);
  useEffect(() => {
    last.current = null;
    missedOnce.current = false;
    const tick = () => setAt(now());
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [departure.departs_at, departure.planned_at]);
  const count = countdown(departure, at, riding);
  const state = { ...count, missed: count.missed && waiting };
  useEffect(() => {
    const before = last.current;
    last.current = state.toDepartS;
    if (state.missed && !missedOnce.current) {
      missedOnce.current = true;
      announce?.(riding ? `${mayHaveLeftText(departure)} ${nextAfterText(departure)}`.trimEnd() : missedSaid(departure));
      onMissed?.();
      return;
    }
    if (before === null || !state.close) return;
    const mark = milestone(before, state.toDepartS);
    if (mark !== null) announce?.(milestoneSaid(departure, mark));
  }, [at]);
  if (compact) {
    return (
      <p className={state.close || state.missed ? "departure-compact notice" : "departure-compact"}>
        <span className="departure-count">{mapLabel(departure, at)}</span>
      </p>
    );
  }
  // Riding, the boarding card counts down to it: being early for it is not cutting it close.
  const close = state.close && !state.missed && !riding;
  if (noticeOnly && (riding || (!close && !state.missed))) return null;
  // Riding, one gone by is said to have left, with the one after, and never stands as the next.
  const left = riding && count.missed;
  return (
    <div className="departure">
      {!left && !noticeOnly && (
        <p className="departure-text">
          <strong>{riding ? departureAheadText(departure) : departureText(departure)}</strong>
        </p>
      )}
      {close && (
        <p className="departure-timer notice">
          {withPlaces(change ? t("Tight change: {time}") : t("Leave within {time} for the {line}"), {
            time: <span className="departure-count">{mmss(state.spareS)}</span>,
            line: vehicleName(departure.vehicle).replace(/^Bus /, "bus "),
          })}
        </p>
      )}
      {(left || state.missed) && <p className="departure-timer notice">{riding ? `${mayHaveLeftText(departure)} ${nextAfterText(departure)}`.trimEnd() : missedSaid(departure)}</p>}
    </div>
  );
}
