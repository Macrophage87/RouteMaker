/**
 * What is said of a train or bus still to board, as it is said: its line and way at the station's door and again on the
 * platform, short, and never a departure already gone. Loaded with Ride mode alone, not with the page.
 */
import { boardZone, clockOf, noLaterText, sourceWord, stationNow, wallClockAt, wallClockOf } from "./departure.ts";
import { t } from "./i18n.ts";
import { boardingGroups, type OnBoardLeg } from "./onBoard.ts";
import type { OnwardPart } from "./onward.ts";
import type { RideTrip, TripWords } from "./rideTrip.ts";

type TransitPart = OnwardPart & { kind: "transit" };

/** "Red Line toward Shady Grove."; two ways that both go there, a sentence each. `off`: a train signed to it shows no end. */
function waySaid(leg: OnBoardLeg, off = ""): string {
  return boardingGroups(leg.trains ?? [{ line: leg.line, toward: leg.toward }], off)
    .map(({ lines, toward }) => {
      const line = lines.reduce((a, b) => t("{a} or {b}", { a, b }));
      return toward ? t("{line} toward {place}.", { line, place: toward }) : t("Board {line}.", { line });
    })
    .join(" ");
}

/** On the platform: "Red Line toward Shady Grove. Get off at Gallery Pl-Chinatown." */
export function platformSaid(leg: OnBoardLeg): string {
  const off = leg.stops[leg.stops.length - 1].name;
  return `${waySaid(leg, off)} ${t("Get off at {name}.", { name: off })}`;
}

/** "Departs 4:28 PM scheduled.": the first of the plan's departures still to come, and that none follows it soon; "" with none, or its times not known. */
function timeSaid({ leg, departure }: TransitPart, nowMs: number): string {
  const now = stationNow(nowMs);
  const times = departure
    ? [departure.departs_at, departure.next_at ?? ""].map((iso) => ({ at: Date.parse(iso), time: clockOf(iso) }))
    : leg.departs
      ? [{ at: wallClockAt(leg.departs, now, boardZone(leg)) ?? NaN, time: wallClockOf(leg.departs, undefined, boardZone(leg)) }]
      : [];
  const next = times.find(({ at }) => at >= now);
  return next ? `${t("Departs {time}.", { time: `${next.time} ${sourceWord(departure ?? leg)}` })} ${departure ? noLaterText(departure) : ""}`.trimEnd() : "";
}

/**
 * A train or bus coming up, as the rider gets to its station or stop, or off the one before it: the way in and the bike
 * rule, the line and its way, the stop to get off (into a station, said on the platform: onBoardStep) and when it leaves.
 * The rest of the plan's words (the one after it, how often, how long) is the card's, but for a last one.
 */
export function boardSaid(part: TransitPart, now: number): string {
  const { leg, enter, rule } = part;
  const time = timeSaid(part, now);
  const into = leg.enterS && !leg.bus && !leg.ferry;
  return [enter, rule, leg.rack ? t("Put your bike on the bus's front rack.") : "", into ? waySaid(leg) : platformSaid(leg), time].filter(Boolean).join(" ");
}

/** The line's end as said: the dock, the lock or the walk to the station; and with no walk to it, the train or bus itself. */
export function finishSaid(trip: Pick<RideTrip, "finish" | "lead" | "onward"> | null, now: number): TripWords | null {
  const first = trip?.onward?.[0];
  if (!trip?.finish || trip.lead === undefined || !first) return trip?.finish ?? null;
  return { ...trip.finish, spoken: [trip.lead, first.kind === "transit" ? boardSaid(first, now) : ""].filter(Boolean).join(" ") };
}
