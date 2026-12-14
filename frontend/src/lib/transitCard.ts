/**
 * The lock screen's turn card and the corner window on a train or bus (Stephen, 2026-12-14: "For riding on transit, it
 * should show the time to the next train/bus and when to get off in those windows"). Waiting to board, the next
 * departure as the boarding card's "Next train" row says it (boardingNext, below: WMATA's live minutes, else
 * the plan's); on board, the time and stops to the stop to get off as the on-board card says them, and "Get off at
 * next stop" once the train has left the stop before. The minute is in the title, so the card changes as it passes.
 */
import { formatDuration } from "./format.ts";
import { t } from "./i18n.ts";
import { boardingGroups, laterDepartureText, liveForBoarding, liveNextText, nextDepartureText, onBoardSecondsLeft, stopsLeftText, type LiveTrain, type OnBoardLeg, type OnBoardState } from "./onBoard.ts";
import type { TurnCard } from "./turnCard.ts";

/** The boarding card's "Next train" row: which train and when, as the card shows it ("3 min", "every 5 min", "8:15 AM"). */
export interface BoardingNext {
  line: string;
  /** Where it is signed to (a live train's sign, else the planned way); null: the stop to get off. */
  toward: string | null;
  text: string;
}

/**
 * The boarding card's next two departures (BoardingCard): WMATA's live trains that make the ride where there are
 * any, else the plan's next departure and the one after; `first` is the "Next train" row, which the lock screen's
 * card and the corner window show too (below), so all three say the same minutes.
 */
export function boardingNext(
  leg: OnBoardLeg,
  departure: { departs: string; departs_at: string; next?: string | null; next_at?: string | null } | null,
  live: { trains: readonly LiveTrain[]; asOf: string | null },
  nowMs: number,
): { live: { line: string; toward: string; minutes: number }[]; next: string | null; later: string | null; first: BoardingNext | null } {
  const off = leg.stops[leg.stops.length - 1].name;
  const groups = boardingGroups(leg.trains?.length ? leg.trains : [{ line: leg.line, toward: leg.toward }], off);
  const trains = liveForBoarding(live.trains, groups, leg.stops, { asOf: live.asOf, nowMs });
  const next = nextDepartureText(leg, departure, nowMs);
  const [soonest] = trains;
  const way = leg.toward && leg.toward !== off ? leg.toward : null;
  const first = soonest
    ? { line: soonest.line, toward: soonest.toward !== off ? soonest.toward : null, text: liveNextText(soonest.minutes) }
    : next
      ? { line: leg.line, toward: way, text: next }
      : null;
  return { live: trains, next, later: laterDepartureText(departure, nowMs), first };
}

/** A transit card's index: no cue's, and not a note's (-1). */
export const TRANSIT_CARD_INDEX = -2;

function arrowOf(leg: OnBoardLeg): TurnCard["arrow"] {
  return leg.bus ? "bus" : "train";
}

/** A later boarding's next departure, with no boarding card up: the plan's, as that card would show it. */
export function plannedNext(leg: OnBoardLeg, nowMs: number): BoardingNext | null {
  const off = leg.stops[leg.stops.length - 1].name;
  const text = nextDepartureText(leg, null, nowMs);
  return text ? { line: leg.line, toward: leg.toward && leg.toward !== off ? leg.toward : null, text } : null;
}

/**
 * Waiting at the stop: "4 min · Red Line", then its way and the stop to get off. `next`: the boarding card's "Next
 * train" row (lib/onBoard.ts boardingNext), or plannedNext; null: the way alone.
 */
export function waitingCard(leg: OnBoardLeg, next: BoardingNext | null): TurnCard {
  const off = leg.stops[leg.stops.length - 1].name;
  const line = next?.line ?? leg.line;
  const toward = next ? next.toward : leg.toward && leg.toward !== off ? leg.toward : null;
  const way = toward ? t("{line} toward {place}", { line, place: toward }) : line;
  const getOff = t("Get off at {name}", { name: off });
  return {
    title: next ? `${next.text} · ${line}` : way,
    body: next ? `${way}\n${getOff}` : getOff,
    still: way,
    arrow: arrowOf(leg),
    index: TRANSIT_CARD_INDEX,
  };
}

/** On board: "Get off in 6 min" and "Union Station · 3 stops left"; "Get off at next stop" once the stop before is left. */
export function onBoardTurnCard(leg: OnBoardLeg, state: OnBoardState, nowMs: number): TurnCard {
  const off = leg.stops[leg.stops.length - 1].name;
  const left = onBoardSecondsLeft(leg, state, nowMs);
  const title = state.saidNext ? t("Get off at next stop") : left !== null ? t("Get off in {time}", { time: formatDuration(left) }) : t("Get off at {name}", { name: off });
  return {
    title,
    body: state.saidNext ? off : `${off} · ${stopsLeftText(leg, state)}`,
    still: t("Get off at {name}", { name: off }),
    arrow: arrowOf(leg),
    index: TRANSIT_CARD_INDEX,
  };
}
