/**
 * Which train the rider is on, and when it gets in, where the phone has no fix (the owner, 2026-12-28: "With no GPS underground, the app
 * goes by the timetable and can be up to about 6 minutes off"). Nearly all of that is not knowing when they left: a train
 * every 6 min, and the plan's guess half of that in. The live next trains the boarding card shows say it: they
 * are read as the rider goes in, on the street too, and the first to come once they are on the platform is theirs
 * (onBoardStep). On it, the same station times for the stop to get off keep it to the train's own running, where the phone
 * has data in the tunnel. Nothing new is asked of the agency: the server keeps one reading for everyone.
 */
import type { StationTimes } from "./api.ts";
import { phoneTime } from "./departure.ts";
import { LIVE_FRESH_MS, liveForBoarding } from "./liveBoarding.ts";
import { boardingGroups, STALE_MS, type OnBoardLeg, type OnBoardState, type TrainDue } from "./onBoard.ts";
import type { OnwardPart, OnwardState } from "./onward.ts";
import { arrivalTrains } from "./stationTimes.ts";

/** How often the stop to get off is asked for, on board with no fix. Our default. */
export const LIVE_RIDE_MS = 60_000;
/** One train's predicted time moves less than this between two readings; one further off is another train. Our default, unmeasured. */
const SAME_TRAIN_MS = 150_000;

/** The stop whose live trains say something of this ride now: the one boarded at till on board, then, with no fix for STALE_MS, the one to get off at. */
export function liveStop(part: OnwardPart | undefined, state: OnwardState | null, now: number): "board" | "off" | null {
  if (part?.kind !== "transit" || part.leg.bus || part.leg.ferry || part.leg.commuter) return null;
  const board = state?.board;
  if (!board || board.boardedAt === null) return "board";
  return board.guessed && !board.guessed.boarded && !board.live ? null : now - Math.max(board.fixAt ?? 0, board.awayAt ?? 0) >= STALE_MS ? "off" : null;
}

/** The ride's trains at a stop of it, soonest first, on the phone's clock; null for no reading, or an old one. `askedAt`: when it was asked for. */
export function trainsDue(leg: OnBoardLeg, times: StationTimes | null, askedAt: number): TrainDue[] | null {
  const own = !leg.system || leg.system === "Metro";
  const asOf = own ? phoneTime(Date.parse(times?.live?.as_of ?? "")) : askedAt;
  if (!times || !(Math.abs(askedAt - asOf) <= LIVE_FRESH_MS)) return null;
  const trains = own ? times.live!.trains : arrivalTrains(times, leg.system!, false);
  const groups = boardingGroups(leg.trains?.length ? leg.trains : [{ line: leg.line, toward: leg.toward }], leg.stops[leg.stops.length - 1].name);
  return liveForBoarding(trains, groups, leg.stops).map(({ line, minutes }) => ({ line, at: asOf + minutes * 60_000 }));
}

/** A reading into the leg followed: the trains to board, or where the one ridden is now due at the stop to get off. */
export function withTrains(leg: OnBoardLeg, board: OnBoardState, stop: "board" | "off", due: readonly TrainDue[], now: number): OnBoardState {
  if (stop === "board") {
    if (board.boardedAt !== null) return board;
    // Those that have come since the last reading are kept: the rider may be on one.
    const gone = (board.trains ?? []).filter((was) => was.at <= now && !due.some((train) => train.line === was.line && Math.abs(train.at - was.at) <= SAME_TRAIN_MS));
    return { ...board, trains: [...gone, ...due].sort((a, b) => a.at - b.at) };
  }
  if (board.boardedAt === null) return board;
  const run = leg.stops[leg.stops.length - 1].after_s * 1000;
  const off = (train: TrainDue) => Math.abs(train.at - run - board.boardedAt!);
  const mine = due.filter((train) => (!board.live || train.line === board.live) && off(train) <= SAME_TRAIN_MS).sort((a, b) => off(a) - off(b))[0];
  if (!mine) return board;
  const { later } = board;
  const after = later === undefined ? [] : due.filter((train) => train !== mine && Math.abs(train.at - run - later) <= SAME_TRAIN_MS);
  return { ...board, boardedAt: mine.at - run, live: mine.line, ...(after.length > 0 ? { later: Math.max(...after.map((train) => train.at - run)) } : {}) };
}
